import hashlib
import logging
import time
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy.exc import DBAPIError

from app.database import Database, create_database
from app.modules.clients import ClientService
from app.modules.clients.schemas.validation_summary import ClientValidationSummary
from app.modules.imports.constants import DEFAULT_IMPORT_CHUNK_SIZE, RULES_VERSION
from app.modules.imports.models.import_attempt import ImportAttempt
from app.modules.imports.repositories.import_records import (
    ImportRepository,
)
from app.modules.imports.schemas.validation_result import (
    ValidationResult,
)
from app.modules.imports.services.client_import import ClientImportService

logger = logging.getLogger(__name__)


@dataclass
class AttemptProgress:
    stage: str = "READING"
    digest: str | None = None


@dataclass(frozen=True)
class ImportResult:
    validation: ValidationResult
    reused: bool


class ImportService:
    """Correct, validate and upsert a file atomically, retaining only one batch of rows."""

    def __init__(self, database: Database, clients: ClientService | None = None) -> None:
        self._database = database
        self._clients = clients if clients is not None else ClientService()
        self._reader = ClientImportService(self._clients)

    def import_csv(
        self,
        source: str | Path,
        *,
        chunk_size: int = DEFAULT_IMPORT_CHUNK_SIZE,
        reprocess: bool = False,
    ) -> ImportResult:
        if type(chunk_size) is not int or chunk_size <= 0:
            raise ValueError("chunk_size must be a positive integer.")
        if type(reprocess) is not bool:
            raise ValueError("reprocess must be a boolean.")
        for number in range(1, 4):
            progress = AttemptProgress()
            attempt_id = self._start_attempt(Path(source).name, number)
            try:
                result = self._import_once(Path(source), chunk_size, reprocess, progress)
            except Exception as error:
                self._finish_attempt(attempt_id, progress, error=error)
                if isinstance(error, DBAPIError):
                    sqlstate = getattr(error.orig, "sqlstate", "") or ""
                    rolled_back = sqlstate in {"40001", "40P01"}
                    disconnected = error.connection_invalidated or sqlstate.startswith("08")
                    # A disconnected COMMIT may have succeeded. Normal imports can
                    # safely retry by hash; forced imports would create a generation.
                    transient = rolled_back or (disconnected and not reprocess)
                    if transient and number < 3:
                        time.sleep(0.2 * number)
                        continue
                raise
            self._finish_attempt(attempt_id, progress, result=result)
            return result
        raise RuntimeError("Import attempts exhausted.")

    def _start_attempt(self, source_name: str, number: int) -> UUID | None:
        attempt_id = uuid4()
        try:
            with self._database.session() as session, session.begin():
                session.add(ImportAttempt(
                    id=attempt_id, source_name=source_name, rules_version=RULES_VERSION,
                    attempt_number=number, status="RUNNING", stage="READING",
                    started_at=datetime.now(timezone.utc),
                ))
            return attempt_id
        except Exception:
            # Audit availability must never hide the actual import error.
            logger.warning("Import attempt audit unavailable.")
            return None

    def _finish_attempt(
        self, attempt_id: UUID | None, progress: AttemptProgress,
        *, result: ImportResult | None = None, error: Exception | None = None,
    ) -> None:
        if attempt_id is None:
            return
        try:
            with self._database.session() as session, session.begin():
                record = session.get(ImportAttempt, attempt_id)
                record.content_sha256 = progress.digest
                record.stage = progress.stage
                record.finished_at = datetime.now(timezone.utc)
                if result is not None:
                    record.status = "REUSED" if result.reused else "SUCCEEDED"
                    record.import_id = result.validation.import_id
                    record.stage = "COMPLETED"
                else:
                    record.status = "FAILED"
                    record.error_code = (
                        "DATABASE_ERROR" if isinstance(error, DBAPIError) else
                        "SOURCE_ERROR" if isinstance(error, OSError) else
                        "VALIDATION_ERROR" if isinstance(error, ValueError) else "PROCESSING_ERROR"
                    )
        except Exception:
            logger.warning("Import attempt audit update unavailable.")

    def _import_once(
        self, source: Path, chunk_size: int, reprocess: bool, progress: AttemptProgress,
    ) -> ImportResult:
        with source.open("rb") as stream, self._database.session() as session, session.begin():
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            progress.digest = digest
            progress.stage = "PROCESSING"
            stream.seek(0)
            repository = ImportRepository(session)
            import_id = (
                repository.start_reprocess(source.name, digest) if reprocess
                else repository.start(source.name, digest)
            )
            if import_id is None:
                return ImportResult(
                    ValidationResult.model_validate(repository.previous_result(digest)), reused=True,
                )
            totals = dict.fromkeys(("total_rows", "valid_rows", "invalid_rows", "total_issues",
                                   "corrected_rows", "incomplete_rows"), 0)
            counters = {field: Counter() for field in ("issues_by_code", "corrections_by_field", "missing_by_field")}
            with closing(self._reader.import_csv(
                stream, session, import_id, chunk_size=chunk_size,
            )) as reports:
                for report in reports:
                    for field in totals:
                        totals[field] += getattr(report, field)
                    counters["issues_by_code"].update(issue.code for issue in report.issues)
                    for field in ("corrections_by_field", "missing_by_field"):
                        counters[field].update(getattr(report, field))
            stream.seek(0)
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("Source CSV changed during processing; import rolled back.")
            summary = ClientValidationSummary(**totals, **{field: dict(value) for field, value in counters.items()})
            progress.stage = "COMMITTING"
            record = repository.finish(import_id, summary)
            return ImportResult(ValidationResult.model_validate(record), reused=False)


def persist_clients_csv(
    source: str | Path,
    *,
    chunk_size: int = DEFAULT_IMPORT_CHUNK_SIZE,
    reprocess: bool = False,
) -> ImportResult:
    database = create_database()
    try:
        return ImportService(database).import_csv(source, chunk_size=chunk_size, reprocess=reprocess)
    finally:
        database.close()
