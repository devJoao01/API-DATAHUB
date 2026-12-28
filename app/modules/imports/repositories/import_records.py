from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.clients.schemas.validation_summary import ClientValidationSummary
from app.modules.imports.constants import RULES_VERSION
from app.modules.imports.models.records import ImportExecution
from app.modules.imports.models.validation_result import ValidationResultRecord


class ImportRepository:
    """PostgreSQL writes; the caller owns the transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def start(self, source_name: str, digest: str) -> UUID | None:
        self._lock_content(digest)
        statement = insert(ImportExecution).values(
            id=uuid4(), source_name=source_name, content_sha256=digest, rules_version=RULES_VERSION,
            status="PROCESSING", started_at=datetime.now(timezone.utc), total_rows=0,
        ).on_conflict_do_nothing(index_elements=[ImportExecution.content_sha256, ImportExecution.generation]).returning(ImportExecution.id)
        return self._session.scalar(statement)

    def _lock_content(self, digest: str) -> None:
        # A stable signed 64-bit key serializes normal and forced imports of one file.
        key = int.from_bytes(bytes.fromhex(digest)[:8], "big", signed=True)
        self._session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    def start_reprocess(self, source_name: str, digest: str) -> UUID:
        self._lock_content(digest)
        previous = self._session.scalar(
            select(ImportExecution).where(ImportExecution.content_sha256 == digest)
            .order_by(ImportExecution.generation.desc()).limit(1)
        )
        record = ImportExecution(
            id=uuid4(), source_name=source_name, content_sha256=digest,
            generation=previous.generation + 1 if previous else 0,
            reprocess_of=previous.id if previous else None, rules_version=RULES_VERSION,
            status="PROCESSING", started_at=datetime.now(timezone.utc), total_rows=0,
        )
        self._session.add(record)
        self._session.flush()
        return record.id

    def previous_result(self, digest: str) -> ValidationResultRecord:
        record = self._session.scalar(
            select(ValidationResultRecord).join(ImportExecution)
            .where(ImportExecution.content_sha256 == digest, ValidationResultRecord.clients_persisted.is_(True))
            .order_by(ImportExecution.generation.desc()).limit(1)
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
