from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from app.database import Base, Database, create_database
from app.modules.imports.models.records import Client, ImportExecution
from app.modules.imports.models.validation_result import ValidationResultRecord
from app.modules.imports.repositories.client_persistence import (
    ClientPersistenceRepository,
)
from app.modules.imports.services.client_persistence import ClientPersistenceService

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
    service = ClientPersistenceService(database)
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
    assert source.read_bytes() == before


def test_failure_after_first_batch_rolls_back_all_writes(database, tmp_path, monkeypatch):
    source = csv_file(tmp_path, VALID + VALID.replace("001;PF;00123456789", "002;PF;00987654321"))
    original = ClientPersistenceRepository.upsert
    calls = 0

    def failing(repository, clients):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("Simulated failure")
        return original(repository, clients)

    with monkeypatch.context() as patch:
        patch.setattr(ClientPersistenceRepository, "upsert", failing)
        with pytest.raises(RuntimeError, match="Simulated failure"):
            ClientPersistenceService(database).import_csv(source, chunk_size=1)
    with database.session() as session:
        for model in (Client, ImportExecution, ValidationResultRecord):
            assert session.scalar(select(func.count()).select_from(model)) == 0
    result = ClientPersistenceService(database).import_csv(source, chunk_size=1)
    assert result.validation.clients.valid_rows == 2


def test_concurrent_identical_file_commits_once(database, tmp_path):
    source = csv_file(tmp_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: ClientPersistenceService(database).import_csv(source), range(2)))
    assert results[0].validation.id == results[1].validation.id
    assert sorted(result.reused for result in results) == [False, True]
    with database.session() as session:
        for model in (Client, ImportExecution, ValidationResultRecord):
            assert session.scalar(select(func.count()).select_from(model)) == 1


def test_duplicate_ids_across_batches_are_not_saved(database, tmp_path):
    result = ClientPersistenceService(database).import_csv(csv_file(tmp_path, VALID + VALID), chunk_size=1)
    assert result.validation.clients.invalid_rows == 2
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(Client)) == 0


def test_invalid_headers_do_not_leave_import_record(database, tmp_path):
    source = tmp_path / "invalid.csv"
    source.write_text("unknown\nvalue\n")
    with pytest.raises(ValueError, match="Missing client columns"):
        ClientPersistenceService(database).import_csv(source)
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(ImportExecution)) == 0


@pytest.mark.parametrize("sqlstate, attempts", [("40001", 2), ("23514", 1)])
def test_retries_only_transient_database_errors(database, tmp_path, monkeypatch, sqlstate, attempts):
    source = csv_file(tmp_path)
    original = ClientPersistenceRepository.upsert
    calls = 0

    def fail_once(repository, clients):
        nonlocal calls
        calls += 1
        original(repository, clients)
        if calls == 1:
            error = Exception("Simulated database failure")
            error.sqlstate = sqlstate
            raise OperationalError(None, None, error)

    monkeypatch.setattr(ClientPersistenceRepository, "upsert", fail_once)
    service = ClientPersistenceService(database)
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
    service = ClientPersistenceService(database)
    original_import = service.import_csv(csv_file(tmp_path))
    updated = csv_file(tmp_path, VALID.replace("Ana;", "Nova;"), name="updated.csv")
    original = ClientPersistenceRepository.finish

    def fail_finish(*args):
        raise RuntimeError("Failure before commit")

    with monkeypatch.context() as patch:
        patch.setattr(ClientPersistenceRepository, "finish", fail_finish)
        with pytest.raises(RuntimeError):
            service.import_csv(updated)
    with database.session() as session:
        client = session.get(Client, "001")
        assert client.nome == "Ana" and client.import_id == original_import.validation.import_id
    assert ClientPersistenceRepository.finish is original


def test_changed_source_rolls_back_import(database, tmp_path, monkeypatch):
    source = csv_file(tmp_path)
    original = ClientPersistenceRepository.upsert

    def mutate_source(repository, clients):
        original(repository, clients)
        source.write_text(HEADER + VALID.replace("Ana;", "Alterada;"))

    monkeypatch.setattr(ClientPersistenceRepository, "upsert", mutate_source)
    with pytest.raises(ValueError, match="changed during processing"):
        ClientPersistenceService(database).import_csv(source)
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(Client)) == 0
        assert session.scalar(select(func.count()).select_from(ImportExecution)) == 0
