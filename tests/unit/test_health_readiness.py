from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.modules.health.routes import _READINESS_QUERY, readiness


def test_readiness_succeeds_when_database_and_required_schema_are_available() -> None:
    session = Mock(spec=Session)
    session.execute.return_value.one.return_value = (True, True, True, True, True, True)

    assert readiness(session) == {"status": "ready"}
    session.execute.assert_called_once_with(_READINESS_QUERY)
    readiness_query = str(_READINESS_QUERY)
    assert "public.client_pending" in readiness_query
    assert "public.pending_clients" not in readiness_query


def test_readiness_fails_when_migrations_have_not_been_applied() -> None:
    session = Mock(spec=Session)
    session.execute.return_value.one.return_value = (False, True, True, True, True, True)

    with pytest.raises(HTTPException) as error:
        readiness(session)

    assert error.value.status_code == 503
    assert error.value.detail == "Service not ready"


def test_readiness_fails_when_a_required_table_is_missing() -> None:
    session = Mock(spec=Session)
    session.execute.return_value.one.return_value = (True, True, True, False, True, True)

    with pytest.raises(HTTPException) as error:
        readiness(session)

    assert error.value.status_code == 503
    assert error.value.detail == "Service not ready"


def test_readiness_does_not_expose_database_errors() -> None:
    session = Mock(spec=Session)
    session.execute.side_effect = OperationalError(
        "SELECT", {}, Exception("password=database-secret")
    )

    with pytest.raises(HTTPException) as error:
        readiness(session)

    assert error.value.status_code == 503
    assert error.value.detail == "Service not ready"
    assert "database-secret" not in str(error.value)


def test_liveness_stays_independent_from_database() -> None:
    from app.modules.health.routes import health

    assert health() == {"status": "ok"}
