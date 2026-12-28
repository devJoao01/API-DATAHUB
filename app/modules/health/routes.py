from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_session

router = APIRouter(tags=["Health"])

_READINESS_QUERY = text(
    """
    SELECT
        EXISTS (SELECT 1 FROM public.alembic_version) AS migrations_applied,
        to_regclass('public.clients') IS NOT NULL AS clients_ready,
        to_regclass('public.client_pending') IS NOT NULL AS pending_clients_ready,
        to_regclass('public.import_records') IS NOT NULL AS imports_ready,
        to_regclass('public.import_attempts') IS NOT NULL AS attempts_ready,
        to_regclass('public.validation_results') IS NOT NULL AS validation_results_ready
    """
)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def readiness(session: Annotated[Session, Depends(get_session)]) -> dict[str, str]:
    """Report readiness only when PostgreSQL and the required schema are available."""
    try:
        ready = all(session.execute(_READINESS_QUERY).one())
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Service not ready") from None

    if not ready:
        raise HTTPException(status_code=503, detail="Service not ready")
    return {"status": "ready"}
