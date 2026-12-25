from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security.authentication import require_access_token
from app.database import get_session
from app.modules.imports.repositories.import_attempts import ImportAttemptRepository
from app.modules.imports.schemas.import_attempt import ImportAttemptResult

router = APIRouter(prefix="/imports/attempts", tags=["Imports"], dependencies=[Depends(require_access_token)])


@router.get("", response_model=list[ImportAttemptResult])
def list_import_attempts(
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    import_id: UUID | None = None,
    status: Literal["RUNNING", "SUCCEEDED", "FAILED", "REUSED"] | None = None,
) -> list[ImportAttemptResult]:
    rows = ImportAttemptRepository(session).list(limit=limit, offset=offset, import_id=import_id, status=status)
    return [ImportAttemptResult.model_validate(row) for row in rows]
