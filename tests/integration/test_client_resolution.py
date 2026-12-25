import asyncio
import json as jsonlib
from decimal import Decimal
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from app.database import Base, Database, create_database, get_session
from app.modules.clients.models.client import Client
from app.modules.clients.models.pending_client import PendingClient
from app.modules.clients.routes import router
from app.modules.clients.schemas.pending_client import PendingResolution
from app.modules.clients.services.pending_resolution import (
    PendingResolutionError,
    PendingResolutionService,
)
from app.modules.imports.services.import_execution import ImportService

HEADER = "cliente_id;tipo_pessoa;cpf_cnpj;nome;email;agencia;data_cadastro;status;renda_mensal\n"
VALID = "001;PF;00123456789;Ana;ana@example.com;0101;2024-02-29;ATIVO;1500,50\n"


class ASGIClient:
    def __init__(self, app):
        self.app = app

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def patch(self, path, **kwargs):
        return self.request("PATCH", path, **kwargs)

    def request(self, method, path, *, headers=None, params=None, json=None):
        async def execute():
            parsed = urlsplit(path)
            messages = []
            body = jsonlib.dumps(json).encode() if json is not None else b""
            request_headers = [(key.lower().encode(), value.encode()) for key, value in (headers or {}).items()]
            request_headers.append((b"content-type", b"application/json"))
            scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                     "method": method, "scheme": "http", "path": parsed.path, "raw_path": parsed.path.encode(),
                     "query_string": (urlencode(params) if params else parsed.query).encode(),
                     "headers": request_headers, "root_path": "", "client": ("127.0.0.1", 1234), "server": ("testserver", 80)}

            async def receive():
                return {"type": "http.request", "body": body, "more_body": False}

            async def send(message):
                messages.append(message)

            await self.app(scope, receive, send)
            status = next(message["status"] for message in messages if message["type"] == "http.response.start")
            payload = jsonlib.loads(b"".join(message.get("body", b"") for message in messages))
            return SimpleNamespace(status_code=status, json=lambda: payload)

        return asyncio.run(execute())


@pytest.fixture
def database():
    base = create_database()
    schema = "resolution_test_" + uuid4().hex
    with base.engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    database = Database(base.engine.execution_options(schema_translate_map={None: schema}))
    try:
        Base.metadata.create_all(database.engine)
        yield database
    finally:
        with base.engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base.close()


def load(database, tmp_path, rows):
    source = tmp_path / (uuid4().hex + ".csv")
    source.write_text(HEADER + rows)
    return ImportService(database).import_csv(source, chunk_size=1)


def test_missing_incoming_values_preserve_existing_but_valid_updates_win(database, tmp_path):
    load(database, tmp_path, VALID)
    load(database, tmp_path, "001;PF;00123456789;;;0101;invalid;ATIVO;invalid\n")
    with database.session() as session:
        client = session.get(Client, "001")
        assert client.nome == "Ana" and client.email == "ana@example.com"
        assert client.renda_mensal == Decimal("1500.50")
        assert client.data_cadastro.isoformat() == "2024-02-29"
        assert client.missing_fields == []
    load(database, tmp_path, VALID.replace("Ana;", "Atualizada;"))
    with database.session() as session:
        assert session.get(Client, "001").nome == "Atualizada"


def test_document_conflict_between_files_is_pending(database, tmp_path):
    load(database, tmp_path, VALID)
    outcome = load(database, tmp_path, VALID.replace("001;PF;", "002;PF;"))
    assert outcome.validation.clients.invalid_rows == 1
    assert outcome.validation.clients.issues_by_code == {"conflicting_document": 1}
    with database.session() as session:
        assert session.get(Client, "002") is None
        pending = session.scalar(select(PendingClient))
        assert pending.source_data["cliente_id"] == "002"


def test_resolution_preserves_original_and_is_idempotent(database, tmp_path):
    load(database, tmp_path, VALID.replace("00123456789", "invalid"))
    with database.session() as session:
        pending = session.scalar(select(PendingClient))
        identifier = pending.id
        original = dict(pending.source_data)
    request = PendingResolution(corrections={"cpf_cnpj": "00123456789"}, clear_fields=["email"])
    with database.session() as session, session.begin():
        result = PendingResolutionService().resolve(session, identifier, request)
        assert result.status == "RESOLVED"
        assert result.source_data == original
        assert result.corrected_data["cpf_cnpj"] == "00123456789"
        client = session.get(Client, "001")
        assert client.email is None and "email" in client.missing_fields
    with database.session() as session, session.begin():
        repeated = PendingResolutionService().resolve(session, identifier, request)
        assert repeated.status == "RESOLVED"
    with database.session() as session, session.begin():
        with pytest.raises(PendingResolutionError, match="different correction"):
            PendingResolutionService().resolve(session, identifier, PendingResolution(corrections={"nome": "Outra"}))


def test_invalid_correction_does_not_write_and_duplicate_requires_new_identifier(database, tmp_path):
    load(database, tmp_path, VALID + VALID.replace("00123456789", "00987654321"))
    with database.session() as session:
        identifier = session.scalar(select(PendingClient.id).order_by(PendingClient.row_index))
    with database.session() as session, session.begin():
        with pytest.raises(PendingResolutionError, match="replacement"):
            PendingResolutionService().resolve(session, identifier, PendingResolution())
    with database.session() as session, session.begin():
        with pytest.raises(PendingResolutionError, match="valid values"):
            PendingResolutionService().resolve(session, identifier, PendingResolution(corrections={"cliente_id": "002", "email": "invalid"}))
    with database.session() as session:
        assert session.get(Client, "002") is None
        assert session.get(PendingClient, identifier).status == "PENDING"


def test_pending_routes_auth_filters_pagination_and_resolution(database, tmp_path, monkeypatch):
    result = load(database, tmp_path, VALID.replace("00123456789", "invalid"))
    monkeypatch.setenv("API_ACCESS_TOKEN", "test-access-token-for-pending-routes-123456")
    app = FastAPI()
    app.include_router(router)

    def dependency():
        with database.session() as session:
            yield session

    app.dependency_overrides[get_session] = dependency
    headers = {"Authorization": "Bearer test-access-token-for-pending-routes-123456"}
    client = ASGIClient(app)
    assert client.get("/clients/pending").status_code == 401
    assert client.get("/clients/pending?limit=101", headers=headers).status_code == 422
    response = client.get("/clients/pending", params={"reason": "invalid_document", "status": "PENDING", "import_id": str(result.validation.import_id), "limit": 1}, headers=headers)
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 1 and len(page["items"]) == 1
    identifier = page["items"][0]["id"]
    assert client.patch(f"/clients/pending/{identifier}/resolve", json={"corrections": {"cpf_cnpj": "00123456789"}}).status_code == 401
    assert client.patch(f"/clients/pending/{identifier}/resolve", json={"clear_fields": ["nome"]}, headers=headers).status_code == 422
    response = client.patch(f"/clients/pending/{identifier}/resolve", json={"corrections": {"cpf_cnpj": "00123456789"}}, headers=headers)
    assert response.status_code == 200 and response.json()["status"] == "RESOLVED"
    assert client.get("/clients/pending?status=PENDING", headers=headers).json()["total"] == 0
    assert client.get("/clients/pending?status=RESOLVED&offset=1", headers=headers).json()["items"] == []


def test_explicit_clear_removes_existing_optional_values(database, tmp_path):
    load(database, tmp_path, VALID)
    load(database, tmp_path, VALID.replace(";0101;", ";invalid;"))
    with database.session() as session:
        identifier = session.scalar(select(PendingClient.id))
    request = PendingResolution(
        corrections={"agencia": "0101"},
        clear_fields=["email", "renda_mensal", "data_cadastro"],
    )
    with database.session() as session, session.begin():
        PendingResolutionService().resolve(session, identifier, request)
    with database.session() as session:
        client = session.get(Client, "001")
        assert client.email is client.renda_mensal is client.data_cadastro is None
        assert set(client.missing_fields) == {"email", "renda_mensal", "data_cadastro"}
        assert client.nome == "Ana"


def test_resolution_rechecks_current_database_conflicts(database, tmp_path):
    load(database, tmp_path, VALID)
    load(database, tmp_path, VALID.replace("001;PF;", "002;PF;"))
    with database.session() as session:
        identifier = session.scalar(select(PendingClient.id))
    with database.session() as session, session.begin():
        with pytest.raises(PendingResolutionError, match="conflicting_document"):
            PendingResolutionService().resolve(session, identifier, PendingResolution())
    with database.session() as session:
        assert session.get(PendingClient, identifier).status == "PENDING"
        assert session.get(Client, "002") is None
    with database.session() as session, session.begin():
        PendingResolutionService().resolve(session, identifier, PendingResolution(corrections={"cpf_cnpj": "00987654321"}))
    with database.session() as session:
        assert session.get(Client, "002").cpf_cnpj == "00987654321"
