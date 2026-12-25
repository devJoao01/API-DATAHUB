from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Event, Lock
from time import monotonic
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from app.database import Base, Database, create_database
from app.modules.clients.models.client import Client
from app.modules.clients.models.pending_client import PendingClient
from app.modules.clients.repositories.clients import ClientRepository
from app.modules.clients.repositories.pending_clients import PendingClientRepository
from app.modules.imports.models.records import ImportExecution
from app.modules.imports.models.validation_result import ValidationResultRecord
from app.modules.imports.repositories.import_records import ImportRepository
from app.modules.imports.services.import_execution import ImportService

HEADER = "cliente_id;tipo_pessoa;cpf_cnpj;nome;email;agencia;data_cadastro;status;renda_mensal\n"
VALID = "001;PF;00123456789;Ana;ana@example.com;0101;2024-02-29;ATIVO;1500,50\n"


@pytest.fixture
def database():
    base = create_database()
    schema = "persistence_test_" + uuid4().hex
    with base.engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    scoped = Database(base.engine.execution_options(schema_translate_map={None: schema}))
    try:
        Base.metadata.create_all(scoped.engine)
        yield scoped
    finally:
        with base.engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base.close()


def csv_file(tmp_path, rows=VALID, name="clients.csv"):
    source = tmp_path / name
    source.write_text(HEADER + rows)
    return source


def test_upserts_accepted_rows_and_reuses_identical_content(database, tmp_path):
    source = csv_file(tmp_path, VALID +
        "002;PF;00987654321;;;0101;invalid;ATIVO;invalid\n" +
        "003;PF;invalid;Rejeitado;x@example.com;0101;2024-02-29;ATIVO;0,00\n")
    before = source.read_bytes()
    service = ImportService(database)
    outcome = service.import_csv(source, chunk_size=1)
    result = outcome.validation
    assert result.clients_persisted and not outcome.reused
    assert result.clients.valid_rows == 2 and result.clients.invalid_rows == 1
    with database.session() as session:
        clients = session.scalars(select(Client).order_by(Client.cliente_id)).all()
        assert len(clients) == 2
        assert clients[0].renda_mensal == Decimal("1500.50")
        assert clients[0].data_cadastro.isoformat() == "2024-02-29"
        assert clients[1].nome == "Não informado"
        assert clients[1].email is clients[1].renda_mensal is clients[1].data_cadastro is None
        assert set(clients[1].missing_fields) == {"nome", "email", "renda_mensal", "data_cadastro"}
        pending = session.scalars(select(PendingClient)).one()
        assert pending.import_id == result.import_id
        assert pending.row_index == "2"
        assert pending.source_data["cpf_cnpj"] == "invalid"
        assert pending.source_data["nome"] == "Rejeitado"
        assert {issue["code"] for issue in pending.issues} == {"invalid_document"}
        assert pending.status == "PENDING"
        assert pending.resolved_at is None and pending.resolved_client_id is None
        execution = session.get(ImportExecution, result.import_id)
        assert (execution.status, execution.total_rows, execution.saved_rows, execution.rejected_rows) == ("PARTIAL", 3, 2, 1)
    renamed = tmp_path / "renamed.csv"
    renamed.write_bytes(before)
    repeated = service.import_csv(renamed)
    assert repeated.reused and repeated.validation.id == result.id
    updated = csv_file(tmp_path, VALID.replace("Ana;", "Ana atualizada;"), name="updated.csv")
    second = service.import_csv(updated)
    assert not second.reused
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(Client)) == 2
        client = session.get(Client, "001")
        assert client.nome == "Ana atualizada"
        assert client.import_id == second.validation.import_id
        assert session.scalar(select(func.count()).select_from(ImportExecution)) == 2
        assert session.scalar(select(func.count()).select_from(PendingClient)) == 1
    assert source.read_bytes() == before


def test_failure_after_first_batch_rolls_back_all_writes(database, tmp_path, monkeypatch):
    source = csv_file(tmp_path, VALID + VALID.replace("001;PF;00123456789", "002;PF;00987654321"))
    original = ClientRepository.upsert
    calls = 0

    def failing(repository, clients):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("Simulated failure")
        return original(repository, clients)

    with monkeypatch.context() as patch:
        patch.setattr(ClientRepository, "upsert", failing)
        with pytest.raises(RuntimeError, match="Simulated failure"):
            ImportService(database).import_csv(source, chunk_size=1)
    with database.session() as session:
        for model in (Client, PendingClient, ImportExecution, ValidationResultRecord):
            assert session.scalar(select(func.count()).select_from(model)) == 0
    result = ImportService(database).import_csv(source, chunk_size=1)
    assert result.validation.clients.valid_rows == 2


def test_concurrent_identical_file_commits_once(database, tmp_path, monkeypatch):
    source = csv_file(tmp_path)
    first_inserted = Event()
    second_started = Event()
    release_first = Event()
    start_lock = Lock()
    backend_ids = []
    original = ImportRepository.start

    def coordinated_start(repository, source_name, digest):
        session = repository._session
        # Bound database waits as well as Python event waits, including failures.
        session.execute(text("SET LOCAL statement_timeout = '15s'"))
        backend_id = session.scalar(text("SELECT pg_backend_pid()"))
        with start_lock:
            backend_ids.append(backend_id)
            first = len(backend_ids) == 1
        if first:
            import_id = original(repository, source_name, digest)
            assert import_id is not None
            first_inserted.set()
            assert release_first.wait(20), "First import was not released"
            return import_id
        second_started.set()
        return original(repository, source_name, digest)

    monkeypatch.setattr(ImportRepository, "start", coordinated_start)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(ImportService(database).import_csv, source)
        try:
            assert first_inserted.wait(5), "First import did not acquire its content hash"
            second = pool.submit(ImportService(database).import_csv, source)
            assert second_started.wait(5), "Second import did not start"
            deadline = monotonic() + 5
            blocked = False
            with database.engine.connect() as connection:
                connection.execute(text("SET LOCAL statement_timeout = '2s'"))
                while monotonic() < deadline:
                    blockers = connection.scalar(
                        text("SELECT pg_blocking_pids(:backend_id)"),
                        {"backend_id": backend_ids[1]},
                    )
                    if backend_ids[0] in blockers:
                        blocked = True
                        break
                    release_first.wait(0.01)
            assert blocked, "Second import never waited on the first transaction"
        finally:
            release_first.set()
        results = [first.result(timeout=20), second.result(timeout=20)]
    assert results[0].validation.id == results[1].validation.id
    assert sorted(result.reused for result in results) == [False, True]
    with database.session() as session:
        for model in (Client, ImportExecution, ValidationResultRecord):
            assert session.scalar(select(func.count()).select_from(model)) == 1


def test_duplicate_ids_across_batches_are_not_saved(database, tmp_path):
    result = ImportService(database).import_csv(csv_file(tmp_path, VALID + VALID), chunk_size=1)
    assert result.validation.clients.invalid_rows == 2
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(Client)) == 0
        pending = session.scalars(select(PendingClient).order_by(PendingClient.row_index)).all()
        assert len(pending) == 2
        assert [row.row_index for row in pending] == ["0", "1"]
        assert all({issue["code"] for issue in row.issues} == {"duplicate_id"} for row in pending)


def test_invalid_headers_do_not_leave_import_record(database, tmp_path):
    source = tmp_path / "invalid.csv"
    source.write_text("unknown\nvalue\n")
    with pytest.raises(ValueError, match="Missing client columns"):
        ImportService(database).import_csv(source)
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(ImportExecution)) == 0


@pytest.mark.parametrize("sqlstate, attempts", [("40001", 2), ("23514", 1)])
def test_retries_only_transient_database_errors(database, tmp_path, monkeypatch, sqlstate, attempts):
    source = csv_file(tmp_path)
    original = ClientRepository.upsert
    calls = 0

    def fail_once(repository, clients):
        nonlocal calls
        calls += 1
        original(repository, clients)
        if calls == 1:
            error = Exception("Simulated database failure")
            error.sqlstate = sqlstate
            raise OperationalError(None, None, error)

    monkeypatch.setattr(ClientRepository, "upsert", fail_once)
    service = ImportService(database)
    if attempts == 1:
        with pytest.raises(OperationalError):
            service.import_csv(source)
    else:
        assert service.import_csv(source).validation.clients.valid_rows == 1
    assert calls == attempts
    with database.session() as session:
        expected = 1 if attempts == 2 else 0
        assert session.scalar(select(func.count()).select_from(Client)) == expected
        assert session.scalar(select(func.count()).select_from(ImportExecution)) == expected


def test_failed_update_preserves_existing_customer(database, tmp_path, monkeypatch):
    service = ImportService(database)
    original_import = service.import_csv(csv_file(tmp_path))
    updated = csv_file(tmp_path, VALID.replace("Ana;", "Nova;"), name="updated.csv")
    original = ImportRepository.finish

    def fail_finish(*args):
        raise RuntimeError("Failure before commit")

    with monkeypatch.context() as patch:
        patch.setattr(ImportRepository, "finish", fail_finish)
        with pytest.raises(RuntimeError):
            service.import_csv(updated)
    with database.session() as session:
        client = session.get(Client, "001")
        assert client.nome == "Ana" and client.import_id == original_import.validation.import_id
    assert ImportRepository.finish is original


def test_changed_source_rolls_back_import(database, tmp_path, monkeypatch):
    source = csv_file(tmp_path)
    original = ClientRepository.upsert

    def mutate_source(repository, clients):
        original(repository, clients)
        source.write_text(HEADER + VALID.replace("Ana;", "Alterada;"))

    monkeypatch.setattr(ClientRepository, "upsert", mutate_source)
    with pytest.raises(ValueError, match="changed during processing"):
        ImportService(database).import_csv(source)
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(Client)) == 0
        assert session.scalar(select(func.count()).select_from(ImportExecution)) == 0


def test_pending_preserves_entire_source_row_and_all_issues(database, tmp_path):
    source = tmp_path / "rejected.csv"
    source.write_text(
        HEADER.rstrip("\n") + ";extra_field\n" +
        "009;PF;invalid;  Nome original  ;bad-email;1;invalid;UNKNOWN;invalid;original value\n"
    )
    result = ImportService(database).import_csv(source, chunk_size=1).validation
    assert result.clients.invalid_rows == 1
    with database.session() as session:
        pending = session.scalars(select(PendingClient)).one()
        assert pending.source_data == {
            "cliente_id": "009", "tipo_pessoa": "PF", "cpf_cnpj": "invalid",
            "nome": "  Nome original  ", "email": "bad-email", "agencia": "1",
            "data_cadastro": "invalid", "status": "UNKNOWN", "renda_mensal": "invalid",
            "extra_field": "original value",
        }
        assert {issue["code"] for issue in pending.issues} == {
            "invalid_document", "invalid_agency", "invalid_status",
        }
        assert len(pending.issues) == result.clients.total_issues
        assert {issue["row_index"] for issue in pending.issues} == {0}
        assert session.scalar(select(func.count()).select_from(Client)) == 0


def test_pending_storage_failure_rolls_back_everything(database, tmp_path, monkeypatch):
    rejected = "002;PF;invalid;Bia;bia@example.com;0101;2024-02-29;ATIVO;0,00\n"
    source = csv_file(tmp_path, VALID + rejected)
    original = PendingClientRepository.add_many
    rejected_writes = 0

    def fail_after_write(repository, rows):
        nonlocal rejected_writes
        result = original(repository, rows)
        if rows:
            rejected_writes += 1
            raise RuntimeError("Pending storage failed")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(PendingClientRepository, "add_many", fail_after_write)
        with pytest.raises(RuntimeError, match="Pending storage failed"):
            ImportService(database).import_csv(source, chunk_size=1)
    assert rejected_writes == 1
    with database.session() as session:
        for model in (Client, PendingClient, ImportExecution, ValidationResultRecord):
            assert session.scalar(select(func.count()).select_from(model)) == 0
    outcome = ImportService(database).import_csv(source, chunk_size=1)
    assert outcome.validation.clients.valid_rows == 1
    assert outcome.validation.clients.invalid_rows == 1


def test_retry_after_pending_insert_does_not_duplicate_rows(database, tmp_path, monkeypatch):
    rejected = "002;PF;invalid;Bia;bia@example.com;0101;2024-02-29;ATIVO;0,00\n"
    source = csv_file(tmp_path, VALID + rejected)
    original = PendingClientRepository.add_many
    rejected_writes = 0

    def fail_once(repository, rows):
        nonlocal rejected_writes
        result = original(repository, rows)
        if rows:
            rejected_writes += 1
            if rejected_writes == 1:
                error = Exception("Transient pending storage failure")
                error.sqlstate = "40001"
                raise OperationalError(None, None, error)
        return result

    monkeypatch.setattr(PendingClientRepository, "add_many", fail_once)
    outcome = ImportService(database).import_csv(source, chunk_size=1)
    assert rejected_writes == 2
    assert outcome.validation.clients.valid_rows == outcome.validation.clients.invalid_rows == 1
    with database.session() as session:
        for model in (Client, PendingClient, ImportExecution, ValidationResultRecord):
            assert session.scalar(select(func.count()).select_from(model)) == 1
