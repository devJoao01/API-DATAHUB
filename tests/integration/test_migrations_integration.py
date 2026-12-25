import shutil
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.util.exc import CommandError
from sqlalchemy import inspect, text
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
                assert inspect(connection).has_table("import_records", schema=schema)
                connection.execute(text("""
                    INSERT INTO import_records
                        (id, source_name, content_sha256, status, started_at, total_rows)
                    VALUES (:id, 'example.csv', :digest, 'PROCESSING', now(), 10)
                """), {"id": uuid4(), "digest": "a" * 64})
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
