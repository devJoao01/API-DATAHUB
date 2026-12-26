from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.imports.models.import_attempt import ImportAttempt


class ImportAttemptRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list(self, *, limit: int, offset: int, import_id: UUID | None, status: str | None):
        query = select(ImportAttempt)
        if import_id is not None:
            query = query.where(ImportAttempt.import_id == import_id)
        if status is not None:
            query = query.where(ImportAttempt.status == status)
        return self._session.scalars(
            query.order_by(ImportAttempt.started_at.desc(), ImportAttempt.id.desc()).limit(limit).offset(offset)
        ).all()
