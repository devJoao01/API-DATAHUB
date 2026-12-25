import hashlib
import time
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.exc import DBAPIError

from app.database import Database, create_database
from app.modules.clients import ClientService, ClientValidationSummary
from app.modules.imports.repositories.import_records import (
    ImportRepository,
)
from app.modules.imports.schemas.validation_result import (
    ValidationResult,
)
from app.modules.imports.services.client_import import ClientImportService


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

    def import_csv(self, source: str | Path, *, chunk_size: int = 50_000) -> ImportResult:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive.")
        for attempt in range(3):
            try:
                return self._import_once(Path(source), chunk_size)
            except DBAPIError as error:
                sqlstate = getattr(error.orig, "sqlstate", "") or ""
                transient = error.connection_invalidated or sqlstate.startswith("08") or sqlstate in {"40001", "40P01"}
                if not transient or attempt == 2:
                    raise
                time.sleep(0.2 * (attempt + 1))
        raise RuntimeError("Import attempts exhausted.")

    def _import_once(self, source: Path, chunk_size: int) -> ImportResult:
        with source.open("rb") as stream, self._database.session() as session, session.begin():
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            stream.seek(0)
            repository = ImportRepository(session)
            import_id = repository.start(source.name, digest)
            if import_id is None:
                return ImportResult(
                    ValidationResult.model_validate(repository.previous_result(digest)), reused=True,
                )
            totals = dict.fromkeys(("total_rows", "valid_rows", "invalid_rows", "total_issues",
                                   "corrected_rows", "incomplete_rows"), 0)
            counters = {field: Counter() for field in ("issues_by_code", "corrections_by_field", "missing_by_field")}
            with closing(self._reader.process_csv(stream, chunk_size=chunk_size)) as batches:
                for batch in batches:
                    report = batch.report
                    for field in totals:
                        totals[field] += getattr(report, field)
                    counters["issues_by_code"].update(issue.code for issue in report.issues)
                    for field in ("corrections_by_field", "missing_by_field"):
                        counters[field].update(getattr(report, field))
                    self._clients.save_batch(batch, session, import_id)
            stream.seek(0)
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("Source CSV changed during processing; import rolled back.")
            summary = ClientValidationSummary(**totals, **{field: dict(value) for field, value in counters.items()})
            record = repository.finish(import_id, summary)
            return ImportResult(ValidationResult.model_validate(record), reused=False)


def persist_clients_csv(source: str | Path, *, chunk_size: int = 50_000) -> ImportResult:
    database = create_database()
    try:
        return ImportService(database).import_csv(source, chunk_size=chunk_size)
    finally:
        database.close()
