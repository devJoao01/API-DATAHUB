import os
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

import pytest
from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.exc import DBAPIError

ROLE_PASSWORDS = {
    "datahub_api": "DB_API_PASSWORD",
    "datahub_collector": "DB_COLLECTOR_PASSWORD",
    "datahub_bi": "DB_BI_PASSWORD",
}


def _role_engine(user: str, password: str) -> Engine:
    return create_engine(
        URL.create(
            "postgresql+psycopg",
            username=user,
            password=password,
            host=os.environ["DB_HOST"],
            port=int(os.environ["DB_PORT"]),
            database=os.environ["DB_NAME"],
        ),
        pool_pre_ping=True,
        hide_parameters=True,
    )


@contextmanager
def _connection(user: str, password: str) -> Iterator[Engine]:
    engine = _role_engine(user, password)
    try:
        yield engine
    finally:
        engine.dispose()


def _assert_permission_denied(connection, statement: str) -> None:
    with pytest.raises(DBAPIError) as error:
        with connection.begin_nested():
            connection.execute(text(statement))
    sqlstate = getattr(error.value.orig, "sqlstate", None) or getattr(error.value.orig, "pgcode", None)
    assert sqlstate == "42501"


def test_database_roles_enforce_application_migration_and_bi_boundaries() -> None:
    required = ["DB_HOST", "DB_PORT", "DB_NAME", "DB_PASSWORD", *ROLE_PASSWORDS.values()]
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        pytest.skip("PostgreSQL role credentials are not configured for this integration test")

    migration_password = os.environ["DB_PASSWORD"]
    with _connection("datahub_migrations", migration_password) as migration_engine:
        with migration_engine.connect() as connection:
            privileges = connection.execute(
                text("""
                    SELECT
                      (SELECT rolsuper FROM pg_roles WHERE rolname = 'datahub_api') AS api_superuser,
                      (SELECT rolsuper FROM pg_roles WHERE rolname = 'datahub_migrations') AS migrations_superuser,
                      (SELECT rolsuper FROM pg_roles WHERE rolname = 'datahub_collector') AS collector_superuser,
                      (SELECT rolsuper FROM pg_roles WHERE rolname = 'datahub_bi') AS bi_superuser,
                      NOT EXISTS (
                        SELECT FROM pg_roles
                        WHERE rolname IN ('datahub_api', 'datahub_migrations', 'datahub_collector', 'datahub_bi')
                          AND (rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
                      ) AS roles_have_no_admin_flags,
                      has_schema_privilege('datahub_migrations', 'public', 'CREATE') AS migration_create,
                      has_schema_privilege('datahub_api', 'public', 'CREATE') AS api_create,
                      has_schema_privilege('datahub_collector', 'public', 'CREATE') AS collector_create,
                      has_table_privilege('datahub_api', 'public.import_records', 'SELECT') AS api_select,
                      has_table_privilege('datahub_api', 'public.import_records', 'INSERT') AS api_insert,
                      has_table_privilege('datahub_api', 'public.import_records', 'UPDATE') AS api_update,
                      has_table_privilege('datahub_api', 'public.import_records', 'DELETE') AS api_delete,
                      has_table_privilege('datahub_collector', 'public.import_records', 'SELECT') AS collector_select,
                      has_table_privilege('datahub_collector', 'public.import_records', 'INSERT') AS collector_insert,
                      has_table_privilege('datahub_collector', 'public.import_records', 'UPDATE') AS collector_update,
                      has_table_privilege('datahub_collector', 'public.import_records', 'DELETE') AS collector_delete,
                      has_table_privilege('datahub_api', 'public.alembic_version', 'SELECT') AS api_reads_revision,
                      has_table_privilege('datahub_api', 'public.alembic_version', 'UPDATE') AS api_writes_revision,
                      has_table_privilege('datahub_collector', 'public.alembic_version', 'UPDATE') AS collector_writes_revision,
                      has_table_privilege('datahub_bi', 'public.bi_clients', 'SELECT') AS bi_reads_view,
                      has_table_privilege('datahub_bi', 'public.bi_clients', 'UPDATE') AS bi_writes_view,
                      has_table_privilege('datahub_bi', 'public.clients', 'SELECT') AS bi_reads_table,
                      NOT EXISTS (
                        SELECT FROM pg_class AS relation
                        JOIN pg_namespace AS namespace ON namespace.oid = relation.relnamespace
                        WHERE namespace.nspname = 'public'
                          AND relation.relkind IN ('r', 'p', 'S', 'v', 'm', 'f')
                          AND relation.relowner <> (SELECT oid FROM pg_roles WHERE rolname = 'datahub_migrations')
                          AND NOT EXISTS (
                            SELECT FROM pg_depend AS extension_member
                            WHERE extension_member.classid = 'pg_class'::regclass
                              AND extension_member.objid = relation.oid
                              AND extension_member.deptype = 'e'
                          )
                      ) AS public_relations_owned_by_migrations,
                      NOT EXISTS (
                        SELECT FROM pg_class AS sequence
                        JOIN pg_namespace AS namespace ON namespace.oid = sequence.relnamespace
                        JOIN pg_depend AS ownership ON ownership.classid = 'pg_class'::regclass
                          AND ownership.objid = sequence.oid
                          AND ownership.refclassid = 'pg_class'::regclass
                          AND ownership.deptype IN ('a', 'i')
                        JOIN pg_class AS table_relation ON table_relation.oid = ownership.refobjid
                        WHERE namespace.nspname = 'public'
                          AND sequence.relkind = 'S'
                          AND sequence.relowner <> table_relation.relowner
                      ) AS owned_sequences_follow_table_owner
                """
                )
            ).one()

            assert not privileges.api_superuser
            assert not privileges.migrations_superuser
            assert not privileges.collector_superuser
            assert not privileges.bi_superuser
            assert privileges.roles_have_no_admin_flags
            assert not privileges.api_create
            assert not privileges.collector_create
            assert not privileges.api_writes_revision
            assert not privileges.collector_writes_revision
            assert not privileges.bi_writes_view
            assert not privileges.bi_reads_table
            assert privileges.public_relations_owned_by_migrations
            assert privileges.owned_sequences_follow_table_owner
            assert privileges.migration_create
            assert privileges.api_select and privileges.api_insert
            assert privileges.api_update and privileges.api_delete
            assert privileges.collector_select and privileges.collector_insert
            assert privileges.collector_update and privileges.collector_delete
            assert privileges.api_reads_revision
            assert privileges.bi_reads_view

            migration_schema = f"provisioning_check_{uuid4().hex}"
            with connection.begin_nested():
                connection.execute(text(f'CREATE SCHEMA "{migration_schema}"'))
                connection.execute(text(f'DROP SCHEMA "{migration_schema}"'))

        sequence_name = f"provisioning_test_{uuid4().hex}"
        with migration_engine.begin() as connection:
            connection.execute(text(f'CREATE SEQUENCE public."{sequence_name}"'))
        try:
            for role, env_name in ROLE_PASSWORDS.items():
                if role == "datahub_bi":
                    continue
                with _connection(role, os.environ[env_name]) as role_engine:
                    with role_engine.connect() as connection:
                        assert connection.scalar(
                            text(f'SELECT nextval(\'public."{sequence_name}"\')')
                        ) >= 1
        finally:
            with migration_engine.begin() as connection:
                connection.execute(text(f'DROP SEQUENCE public."{sequence_name}"'))

    for role, env_name in ROLE_PASSWORDS.items():
        with _connection(role, os.environ[env_name]) as role_engine:
            with role_engine.connect() as connection:
                if role == "datahub_bi":
                    connection.execute(text("SELECT count(*) FROM public.bi_clients")).scalar_one()
                    _assert_permission_denied(connection, "SELECT count(*) FROM public.clients")
                    _assert_permission_denied(
                        connection, "UPDATE public.bi_clients SET cliente_id = cliente_id"
                    )
                else:
                    transaction = connection.begin()
                    try:
                        connection.execute(
                            text("""
                            INSERT INTO public.import_records
                                (id, source_name, content_sha256, status, started_at, total_rows)
                            VALUES (gen_random_uuid(), 'role-provisioning-test.csv',
                                    :content_hash, 'PROCESSING', now(), 0)
                            """),
                            {"content_hash": uuid4().hex * 2},
                        )
                    finally:
                        transaction.rollback()
                    _assert_permission_denied(
                        connection,
                        "CREATE TABLE public.role_provisioning_forbidden (id integer)",
                    )
