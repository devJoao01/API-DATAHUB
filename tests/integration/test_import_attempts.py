from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from app.database import Base, Database, create_database
from app.modules.clients.models.client import Client
from app.modules.clients.repositories.clients import ClientRepository
from app.modules.imports.constants import RULES_VERSION
from app.modules.imports.models.import_attempt import ImportAttempt
from app.modules.imports.models.records import ImportExecution
from app.modules.imports.services.import_execution import ImportService

HEADER = "cliente_id;tipo_pessoa;cpf_cnpj;nome;email;agencia;data_cadastro;status;renda_mensal\n"
ROW = "001;PF;00123456789;Ana;ana@example.com;0101;2024-02-29;ATIVO;1500,50\n"


@pytest.fixture
def audit_database():
    base = create_database()
    schema = "attempts_test_" + uuid4().hex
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


def test_reprocess_links_history_and_normal_repeat_returns_latest(audit_database, tmp_path):
    source = tmp_path / "clients.csv"
    source.write_text(HEADER + ROW)
    service = ImportService(audit_database)
    first = service.import_csv(source)
    second = service.import_csv(source, reprocess=True)
    repeated = service.import_csv(source)
    assert not first.reused and not second.reused and repeated.reused
    assert first.validation.id != second.validation.id == repeated.validation.id
    with audit_database.session() as session:
        imports = session.scalars(select(ImportExecution).order_by(ImportExecution.generation)).all()
        assert [row.generation for row in imports] == [0, 1]
        assert imports[1].reprocess_of == imports[0].id
        assert all(row.rules_version == RULES_VERSION for row in imports)
        attempts = session.scalars(select(ImportAttempt).order_by(ImportAttempt.started_at)).all()
        assert [row.status for row in attempts] == ["SUCCEEDED", "SUCCEEDED", "REUSED"]
        assert all(row.finished_at is not None and row.error_code is None for row in attempts)
        assert session.scalar(select(func.count()).select_from(Client)) == 1
        assert session.get(Client, "001").renda_mensal == Decimal("1500.50")


def test_failure_rolls_back_data_but_keeps_safe_attempt(audit_database, tmp_path):
    source = tmp_path / "bad.csv"
    source.write_text("unknown\nprivate@example.com\n")
    with pytest.raises(ValueError):
        ImportService(audit_database).import_csv(source)
    with audit_database.session() as session:
        attempt = session.scalars(select(ImportAttempt)).one()
        assert attempt.status == "FAILED" and attempt.error_code == "VALIDATION_ERROR"
        assert attempt.stage == "PROCESSING" and attempt.content_sha256 is not None
        assert attempt.import_id is None and attempt.finished_at is not None
        assert "private" not in attempt.error_code
        assert session.scalar(select(func.count()).select_from(ImportExecution)) == 0


def test_missing_source_is_audited_without_hash(audit_database, tmp_path):
    with pytest.raises(FileNotFoundError):
        ImportService(audit_database).import_csv(tmp_path / "absent.csv")
    with audit_database.session() as session:
        attempt = session.scalars(select(ImportAttempt)).one()
        assert attempt.status == "FAILED" and attempt.error_code == "SOURCE_ERROR"
        assert attempt.stage == "READING" and attempt.content_sha256 is None


def test_transient_failure_retains_each_attempt(audit_database, tmp_path, monkeypatch):
    source = tmp_path / "retry.csv"
    source.write_text(HEADER + ROW)
    original = ClientRepository.upsert
    calls = 0

    def transient_once(repository, clients):
        nonlocal calls
        calls += 1
        original(repository, clients)
        if calls == 1:
            error = Exception("sensitive internal message")
            error.sqlstate = "40001"
            raise OperationalError(None, None, error)

    monkeypatch.setattr(ClientRepository, "upsert", transient_once)
    result = ImportService(audit_database).import_csv(source)
    with audit_database.session() as session:
        attempts = session.scalars(select(ImportAttempt).order_by(ImportAttempt.started_at)).all()
        assert [row.attempt_number for row in attempts] == [1, 2]
        assert [row.status for row in attempts] == ["FAILED", "SUCCEEDED"]
        assert attempts[0].error_code == "DATABASE_ERROR"
        assert attempts[0].import_id is None
        assert attempts[1].import_id == result.validation.import_id
        assert session.scalar(select(func.count()).select_from(Client)) == 1


def test_audit_failure_does_not_hide_import_or_source_error(audit_database, tmp_path, monkeypatch):
    source = tmp_path / "clients.csv"
    source.write_text(HEADER + ROW)
    original = audit_database.session

    def failing_audit():
        raise RuntimeError("audit unavailable")

    service = ImportService(audit_database)
    monkeypatch.setattr(audit_database, "session", failing_audit)
    assert service._start_attempt(source.name, 1) is None
    monkeypatch.setattr(audit_database, "session", original)
    # Finalizing a missing audit record must not turn a committed import into failure.
    monkeypatch.setattr(service, "_start_attempt", lambda *_: uuid4())
    assert service.import_csv(source).validation.clients_persisted


def test_attempt_endpoint_authentication_filters_and_pagination(audit_database, tmp_path, monkeypatch):
    import asyncio
    import json
    from urllib.parse import urlsplit

    from fastapi import FastAPI

    from app.database import get_session
    from app.modules.imports.routes import router

    token = "audit-test-token-" * 4
    monkeypatch.setenv("API_ACCESS_TOKEN", token)
    source = tmp_path / "clients.csv"
    source.write_text(HEADER + ROW)
    service = ImportService(audit_database)
    result = service.import_csv(source)
    service.import_csv(source)
    app = FastAPI()
    app.include_router(router)

    def provide_session():
        with audit_database.session() as session:
            yield session

    app.dependency_overrides[get_session] = provide_session

    async def request(path, authorization=None):
        url = urlsplit(path)
        messages = []
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "GET", "scheme": "http", "path": url.path, "raw_path": url.path.encode(),
            "query_string": url.query.encode(), "headers": [] if authorization is None else [
                (b"authorization", f"Bearer {authorization}".encode()),
            ], "root_path": "", "client": ("127.0.0.1", 1234), "server": ("testserver", 80),
        }

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            messages.append(message)

        await app(scope, receive, send)
        status = next(item["status"] for item in messages if item["type"] == "http.response.start")
        return status, json.loads(b"".join(item.get("body", b"") for item in messages))

    assert asyncio.run(request("/imports/attempts"))[0] == 401
    assert asyncio.run(request("/imports/attempts", "wrong"))[0] == 401
    status, rows = asyncio.run(request("/imports/attempts?limit=1", token))
    assert status == 200 and len(rows) == 1 and rows[0]["status"] == "REUSED"
    assert "source_name" not in rows[0] and "error" not in rows[0]
    status, rows = asyncio.run(request(
        f"/imports/attempts?status=SUCCEEDED&import_id={result.validation.import_id}", token,
    ))
    assert status == 200 and len(rows) == 1
    assert asyncio.run(request("/imports/attempts?offset=2", token)) == (200, [])
    for query in ("limit=0", "limit=101", "offset=-1", "status=INVALID"):
        assert asyncio.run(request("/imports/attempts?" + query, token))[0] == 422


@pytest.mark.parametrize("reprocess", [False, True])
def test_uncertain_commit_only_retries_normal_imports(audit_database, tmp_path, monkeypatch, reprocess):
    source = tmp_path / "uncertain.csv"
    source.write_text(HEADER + ROW)
    service = ImportService(audit_database)
    # In forced mode, begin with a committed generation zero to verify that the
    # ambiguous operation creates exactly one additional generation.
    if reprocess:
        service.import_csv(source)
    original = service._import_once
    calls = 0

    def committed_then_disconnected(*args):
        nonlocal calls
        calls += 1
        result = original(*args)
        if calls == 1:
            error = Exception("Connection lost after server confirmed commit")
            error.sqlstate = "08006"
            raise OperationalError(None, None, error, connection_invalidated=True)
        return result

    monkeypatch.setattr(service, "_import_once", committed_then_disconnected)
    if reprocess:
        with pytest.raises(OperationalError):
            service.import_csv(source, reprocess=True)
        assert calls == 1
    else:
        result = service.import_csv(source)
        assert result.reused and calls == 2
    with audit_database.session() as session:
        generations = session.scalars(select(ImportExecution.generation).order_by(ImportExecution.generation)).all()
        assert generations == ([0, 1] if reprocess else [0])
        attempts = session.scalars(select(ImportAttempt).order_by(ImportAttempt.started_at)).all()
        failed = [row for row in attempts if row.status == "FAILED"]
        assert len(failed) == 1 and failed[0].error_code == "DATABASE_ERROR"
        assert session.scalar(select(func.count()).select_from(Client)) == 1


def test_forced_reprocessing_retries_confirmed_serialization_rollback(audit_database, tmp_path, monkeypatch):
    source = tmp_path / "rollback.csv"
    source.write_text(HEADER + ROW)
    service = ImportService(audit_database)
    service.import_csv(source)
    original = ClientRepository.upsert
    calls = 0

    def rolled_back_once(repository, clients):
        nonlocal calls
        calls += 1
        original(repository, clients)
        if calls == 1:
            error = Exception("Serialization rollback")
            error.sqlstate = "40001"
            raise OperationalError(None, None, error)

    monkeypatch.setattr(ClientRepository, "upsert", rolled_back_once)
    result = service.import_csv(source, reprocess=True)
    assert not result.reused and calls == 2
    with audit_database.session() as session:
        assert session.scalars(select(ImportExecution.generation).order_by(ImportExecution.generation)).all() == [0, 1]
