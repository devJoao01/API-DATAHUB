import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.util.exc import CommandError
from sqlalchemy import Connection, inspect, text
from sqlalchemy.exc import IntegrityError

from app.database import create_database

ROOT = Path(__file__).resolve().parents[2]


def test_upgrade_and_downgrade_in_isolated_schema(tmp_path: Path) -> None:
    shutil.copytree(ROOT / "migrations", tmp_path / "migrations")
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(tmp_path / "migrations"))
    revision = command.revision(config, message="migration lifecycle check")
    path = Path(revision.path)
    source = path.read_text().replace(
        "    pass", '    op.create_table("migration_probe", sa.Column("id", sa.Integer))', 1
    )
    source = source.replace("    pass", '    op.drop_table("migration_probe")', 1)
    path.write_text(source)

    database = create_database()
    schema = "migration_test_" + uuid4().hex
    try:
        with database.engine.connect() as connection:
            # PostgreSQL rolls back the schema and all migration changes on exit.
            transaction = connection.begin()
            try:
                connection.execute(text(f'CREATE SCHEMA "{schema}"'))
                connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
                config.attributes["connection"] = connection

                command.upgrade(config, "head")
                assert inspect(connection).has_table("migration_probe", schema=schema)
                assert MigrationContext.configure(connection).get_current_revision() == revision.revision

                assert inspect(connection).has_table("clients", schema=schema)
                assert inspect(connection).has_table("client_pending", schema=schema)
                assert set(inspect(connection).get_view_names(schema=schema)) == {
                    "bi_clients", "bi_incomplete_clients", "bi_pending_clients",
                    "bi_pending_reasons", "bi_import_history", "bi_import_attempts",
                }
                assert inspect(connection).has_table("import_records", schema=schema)
                import_id = uuid4()
                connection.execute(text("""
                    INSERT INTO import_records
                        (id, source_name, content_sha256, status, started_at, total_rows)
                    VALUES (:id, 'example.csv', :digest, 'PROCESSING', now(), 10)
                """), {"id": import_id, "digest": "a" * 64})
                with pytest.raises(IntegrityError), connection.begin_nested():
                    connection.execute(text("""
                        INSERT INTO import_records
                            (id, source_name, content_sha256, status, started_at, total_rows)
                        VALUES (:id, 'renamed.csv', :digest, 'PROCESSING', now(), 10)
                    """), {"id": uuid4(), "digest": "a" * 64})

                connection.execute(text("""
                    INSERT INTO clients
                        (cliente_id, tipo_pessoa, cpf_cnpj, nome, agencia,
                         data_cadastro, status, renda_mensal, import_id, missing_fields)
                    SELECT 'test-missing', 'PF', '00123456789', 'Não informado', '0101',
                           NULL, 'SUSPENSO', NULL, id, '["nome", "renda_mensal", "data_cadastro"]'::jsonb
                    FROM import_records
                """))
                missing = connection.execute(text(
                    "SELECT renda_mensal, data_cadastro, missing_fields FROM clients WHERE cliente_id = 'test-missing'"
                )).one()
                assert missing.renda_mensal is None and missing.data_cadastro is None
                assert missing.missing_fields == ["nome", "renda_mensal", "data_cadastro"]
                assert connection.scalar(text("SELECT count(*) FROM bi_incomplete_clients")) == 1
                assert connection.scalar(text("SELECT count(*) FROM bi_import_history")) == 1
                _assert_pending_client_constraints(connection, import_id)
                connection.execute(text("DELETE FROM client_pending"))
                connection.execute(text("DELETE FROM clients WHERE cliente_id = 'test-missing'"))

                command.downgrade(config, "base")
                assert not inspect(connection).has_table("migration_probe", schema=schema)
                assert not inspect(connection).has_table("clients", schema=schema)
                assert not inspect(connection).has_table("client_pending", schema=schema)
                assert not inspect(connection).has_table("import_records", schema=schema)
                assert MigrationContext.configure(connection).get_current_revision() is None
                with pytest.raises(CommandError, match="Target database is not up to date"):
                    command.check(config)
            finally:
                transaction.rollback()
    finally:
        database.close()


def _assert_pending_client_constraints(connection: Connection, import_id: UUID) -> None:
    """Exercise constraints on Alembic-created tables, retaining the outer transaction."""
    pending_id = uuid4()
    connection.execute(text("""
        INSERT INTO client_pending (id, import_id, row_index, source_data, issues)
        VALUES (:id, :import_id, '12', '{"cliente_id": "duplicate"}'::jsonb,
                '[{"code": "duplicate_id"}]'::jsonb)
    """), {"id": pending_id, "import_id": import_id})
    pending = connection.execute(text("""
        SELECT status, source_data, issues, created_at, resolved_at, resolved_client_id
        FROM client_pending WHERE id = :id
    """), {"id": pending_id}).one()
    assert pending.status == "PENDING"
    assert pending.source_data == {"cliente_id": "duplicate"}
    assert pending.issues == [{"code": "duplicate_id"}]
    assert pending.created_at is not None
    assert pending.resolved_at is None
    assert pending.resolved_client_id is None

    resolved_at = datetime.now(UTC)
    valid = {
        "import_id": import_id, "row_index": "13", "status": "PENDING",
        "resolved_at": None, "resolved_client_id": None,
    }
    invalid_cases = [
        ({"row_index": "12"}, "uq_client_pending_import_row"),
        ({"status": "INVALID"}, "ck_client_pending_status"),
        ({"resolved_at": resolved_at}, "ck_client_pending_resolution"),
        ({"status": "RESOLVED"}, "ck_client_pending_resolution"),
        ({"import_id": uuid4()}, "client_pending_import_id_fkey"),
        ({"status": "RESOLVED", "resolved_at": resolved_at,
          "resolved_client_id": "nonexistent-client"}, "client_pending_resolved_client_id_fkey"),
    ]
    insert = text("""
        INSERT INTO client_pending
            (id, import_id, row_index, source_data, issues, status, resolved_at, resolved_client_id)
        VALUES (:id, :import_id, :row_index, '{}'::jsonb, '[]'::jsonb,
                :status, :resolved_at, :resolved_client_id)
    """)
    for overrides, constraint in invalid_cases:
        with pytest.raises(IntegrityError) as error, connection.begin_nested():
            connection.execute(insert, {**valid, **overrides, "id": uuid4()})
        assert error.value.orig.diag.constraint_name == constraint

    connection.execute(text("""
        UPDATE client_pending
        SET status = 'RESOLVED', resolved_at = :resolved_at, resolved_client_id = 'test-missing'
        WHERE id = :id
    """), {"id": pending_id, "resolved_at": resolved_at})
    resolved = connection.execute(text("""
        SELECT status, resolved_at, resolved_client_id FROM client_pending WHERE id = :id
    """), {"id": pending_id}).one()
    assert resolved.status == "RESOLVED"
    assert resolved.resolved_at == resolved_at
    assert resolved.resolved_client_id == "test-missing"
    assert connection.scalar(text("SELECT count(*) FROM client_pending")) == 1
    assert connection.scalar(text("SELECT status FROM bi_pending_clients")) == "RESOLVED"
    assert connection.scalar(text("SELECT reason FROM bi_pending_reasons")) == "duplicate_id"
