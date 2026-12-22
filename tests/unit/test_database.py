import asyncio
from collections.abc import Iterator
from unittest.mock import Mock

import pytest
from fastapi import FastAPI, Request
from sqlalchemy import URL, create_engine

from app.database import Database, create_database, get_session
from app.main import lifespan


@pytest.fixture
def database() -> Iterator[Database]:
    engine = create_engine(URL.create("postgresql+psycopg", host="unused"))
    instance = Database(engine)
    try:
        yield instance
    finally:
        instance.close()


@pytest.fixture
def database_environment(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    values = {
        "DB_HOST": "database.example",
        "DB_PORT": "5432",
        "DB_NAME": "datahub",
        "DB_USER": "datahub",
        "DB_PASSWORD": "sample/@:#?% secret",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    return values


def test_url_preserves_special_password_characters(database_environment: dict[str, str]) -> None:
    database = create_database()
    try:
        assert database.engine.url.drivername == "postgresql+psycopg"
        assert database.engine.url.password == database_environment["DB_PASSWORD"]
        assert database.engine.url.host == database_environment["DB_HOST"]
        assert database.engine.url.port == 5432
        assert database.engine.url.database == "datahub"
        assert database.engine.hide_parameters is True
        assert database.engine.pool.checkedout() == 0
    finally:
        database.close()


@pytest.mark.parametrize("name", ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"])
def test_missing_configuration_does_not_expose_values(
    name: str, database_environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(name)

    with pytest.raises(ValueError) as error:
        create_database()

    assert name in str(error.value)
    assert database_environment["DB_PASSWORD"] not in str(error.value)


@pytest.mark.parametrize("port", ["0", "65536", "not-a-port"])
def test_rejects_invalid_ports(
    port: str, database_environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DB_PORT", port)

    with pytest.raises(ValueError, match="DB_PORT must be an integer between 1 and 65535"):
        create_database()


def test_session_context_closes_uncommitted_transactions(database: Database) -> None:
    with database.session() as session:
        session.begin()
        assert session.in_transaction()
        assert session.autoflush is False
        assert session.expire_on_commit is False
        assert session.get_bind() is database.engine

    assert not session.in_transaction()


def test_session_context_closes_after_failure(database: Database) -> None:
    with pytest.raises(RuntimeError, match="Operation failed"):
        with database.session() as session:
            session.begin()
            raise RuntimeError("Operation failed")

    assert not session.in_transaction()


def test_request_dependencies_have_independent_sessions(database: Database) -> None:
    application = FastAPI()
    application.state.database = database
    first = get_session(Request({"type": "http", "app": application}))
    second = get_session(Request({"type": "http", "app": application}))
    first_session = next(first)
    second_session = next(second)
    try:
        assert first_session is not second_session
        first_session.begin()
        second_session.begin()
    finally:
        first.close()
        second.close()

    assert not first_session.in_transaction()
    assert not second_session.in_transaction()


@pytest.mark.parametrize("fail", [False, True])
def test_lifespan_releases_database_on_exit(fail: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    database = Mock(spec=Database)
    monkeypatch.setattr("app.main.create_database", lambda: database)
    application = FastAPI()

    async def run() -> None:
        async with lifespan(application):
            assert application.state.database is database
            if fail:
                raise RuntimeError("Application stopped")

    if fail:
        with pytest.raises(RuntimeError, match="Application stopped"):
            asyncio.run(run())
    else:
        asyncio.run(run())

    database.close.assert_called_once_with()
