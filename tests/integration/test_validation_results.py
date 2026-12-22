import asyncio
import json
from uuid import uuid4

from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import create_database, get_session
from app.modules.imports.models.validation_result import ValidationResultRecord
from app.modules.imports.repositories.validation_results import (
    ValidationResultRepository,
)
from app.modules.imports.routes import router
from app.modules.imports.schemas.validation_result import ClientValidationSummary


async def request(app: FastAPI, path: str, token: str | None) -> tuple[int, dict]:
    messages = []
    headers = [] if token is None else [(b"authorization", f"Bearer {token}".encode())]
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "GET", "scheme": "http", "path": path, "raw_path": path.encode(),
        "query_string": b"", "headers": headers, "root_path": "",
        "client": ("127.0.0.1", 1234), "server": ("testserver", 80),
    }

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages)
    return status, json.loads(body)


def test_saved_summary_is_available_only_with_valid_token(monkeypatch) -> None:
    token = "t" * 48
    monkeypatch.setenv("API_ACCESS_TOKEN", token)
    database = create_database()
    try:
        with database.engine.connect() as connection, connection.begin():
            schema = "validation_test_" + uuid4().hex
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            ValidationResultRecord.__table__.create(connection)
            with Session(connection, join_transaction_mode="create_savepoint") as session:
                summary = ClientValidationSummary(
                    total_rows=3, valid_rows=2, invalid_rows=1,
                    total_issues=1, issues_by_code={"required_name": 1},
                )
                record = ValidationResultRepository(session).add(summary)
                session.commit()
                app = FastAPI()
                app.include_router(router)

                def provide_session():
                    yield session

                app.dependency_overrides[get_session] = provide_session
                path = f"/imports/validations/{record.id}"
                assert asyncio.run(request(app, path, None))[0] == 401
                assert asyncio.run(request(app, path, "wrong"))[0] == 401
                status, body = asyncio.run(request(app, path, token))
                assert status == 200
                assert body["clients"] == summary.model_dump()
                assert body["clients_persisted"] is False
                assert "files" not in body
                assert asyncio.run(request(app, f"/imports/validations/{uuid4()}", token))[0] == 404
            # Roll back the complete test schema, including any committed savepoint.
            connection.rollback()
    finally:
        database.close()
