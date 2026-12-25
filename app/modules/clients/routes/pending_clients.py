from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security.authentication import require_access_token
from app.database import get_session
from app.modules.clients.models.pending_client import PendingClient
from app.modules.clients.schemas.pending_client import (
    PendingClientPage,
    PendingClientResult,
    PendingResolution,
)
from app.modules.clients.services.pending_resolution import (
    PendingResolutionError,
    PendingResolutionService,
)

router = APIRouter(prefix="/clients/pending", tags=["Clients"], dependencies=[Depends(require_access_token)])


@router.get("", response_model=PendingClientPage)
def list_pending_clients(
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    import_id: UUID | None = None,
    reason: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    status: Literal["PENDING", "RESOLVED"] | None = None,
) -> PendingClientPage:
    conditions = []
    if import_id is not None:
        conditions.append(PendingClient.import_id == import_id)
    if status is not None:
        conditions.append(PendingClient.status == status)
    if reason is not None:
        conditions.append(PendingClient.issues.contains([{"code": reason}]))
    total = session.scalar(select(func.count()).select_from(PendingClient).where(*conditions))
    records = session.scalars(select(PendingClient).where(*conditions).order_by(
        PendingClient.created_at, PendingClient.id,
    ).limit(limit).offset(offset)).all()
    return PendingClientPage(items=[PendingClientResult.model_validate(row) for row in records],
                             total=total, limit=limit, offset=offset)


@router.patch("/{pending_id}/resolve", response_model=PendingClientResult)
def resolve_pending_client(
    pending_id: UUID, request: PendingResolution,
    session: Annotated[Session, Depends(get_session)],
) -> PendingClientResult:
    try:
        with session.begin():
            pending = PendingResolutionService().resolve(session, pending_id, request)
            result = PendingClientResult.model_validate(pending)
        return result
    except PendingResolutionError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from None
