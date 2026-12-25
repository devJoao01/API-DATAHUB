from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.clients import ClientValidationSummary
from app.modules.imports.models.records import ImportExecution
from app.modules.imports.models.validation_result import ValidationResultRecord


class ImportRepository:
    """PostgreSQL writes; the caller owns the transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def start(self, source_name: str, digest: str) -> UUID | None:
        statement = insert(ImportExecution).values(
            id=uuid4(), source_name=source_name, content_sha256=digest,
            status="PROCESSING", started_at=datetime.now(timezone.utc), total_rows=0,
        ).on_conflict_do_nothing(index_elements=[ImportExecution.content_sha256]).returning(ImportExecution.id)
        return self._session.scalar(statement)

    def previous_result(self, digest: str) -> ValidationResultRecord:
        record = self._session.scalar(
            select(ValidationResultRecord).join(ImportExecution)
            .where(ImportExecution.content_sha256 == digest, ValidationResultRecord.clients_persisted.is_(True))
        )
        if record is None:
            raise ValueError("Import already exists without a completed persistence result.")
        return record

    def finish(self, import_id: UUID, summary: ClientValidationSummary) -> ValidationResultRecord:
        execution = self._session.get(ImportExecution, import_id)
        execution.total_rows = summary.total_rows
        execution.saved_rows = summary.valid_rows
        execution.rejected_rows = summary.invalid_rows
        execution.status = "PARTIAL" if summary.invalid_rows else "COMPLETED"
        execution.finished_at = datetime.now(timezone.utc)
        record = ValidationResultRecord(
            id=uuid4(), import_id=import_id, clients=summary.model_dump(), clients_persisted=True,
        )
        self._session.add(record)
        self._session.flush()
        return record
