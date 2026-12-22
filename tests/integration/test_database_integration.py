from collections.abc import Iterator

import pytest
from sqlalchemy import text

from app.database import Database, create_database


@pytest.fixture
def database() -> Iterator[Database]:
    instance = create_database()
    try:
        yield instance
    finally:
        instance.close()


def test_connects_to_postgresql(database: Database) -> None:
    with database.session() as session:
        assert session.scalar(text("SELECT 1")) == 1
        assert session.scalar(text("SELECT current_database()")) == database.engine.url.database

    assert database.engine.pool.checkedout() == 0


def test_uncommitted_changes_are_rolled_back(database: Database) -> None:
    # This table exists only on this test's pooled connection and disappears on dispose.
    with database.session() as session:
        session.execute(text(
            "CREATE TEMPORARY TABLE datahub_session_check (value integer) ON COMMIT PRESERVE ROWS"
        ))
        session.commit()

    with database.session() as session:
        session.execute(text("INSERT INTO pg_temp.datahub_session_check VALUES (1)"))

    with database.session() as session:
        assert session.scalar(text("SELECT count(*) FROM pg_temp.datahub_session_check")) == 0

    with pytest.raises(RuntimeError, match="Operation failed"):
        with database.session() as session:
            session.execute(text("INSERT INTO pg_temp.datahub_session_check VALUES (2)"))
            raise RuntimeError("Operation failed")

    with database.session() as session:
        assert session.scalar(text("SELECT count(*) FROM pg_temp.datahub_session_check")) == 0
        session.execute(text("INSERT INTO pg_temp.datahub_session_check VALUES (3)"))
        session.commit()

    with database.session() as session:
        assert session.scalar(text("SELECT count(*) FROM pg_temp.datahub_session_check")) == 1

    assert database.engine.pool.checkedout() == 0
