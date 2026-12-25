import hashlib
import time
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.exc import DBAPIError

from app.database import Database, create_database
from app.modules.imports.processing.client_mapper import ClientPersistenceMapper
from app.modules.imports.repositories.client_persistence import (
    ClientPersistenceRepository,
)
from app.modules.imports.schemas.validation_result import (
    ClientValidationSummary,
    ValidationResult,
)
from app.modules.imports.services.client_import import ClientImportService


@dataclass(frozen=True)
class ClientPersistenceResult:
    validation: ValidationResult
    reused: bool


class ClientPersistenceService:
    """Correct, validate and upsert a file atomically, retaining only one batch of rows."""

    def __init__(self, database: Database) -> None:
        self._database = database
        self._validator = ClientImportService()
        self._mapper = ClientPersistenceMapper()

    def import_csv(self, source: str | Path, *, chunk_size: int = 50_000) -> ClientPersistenceResult:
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

    def _import_once(self, source: Path, chunk_size: int) -> ClientPersistenceResult:
        with source.open("rb") as stream, self._database.session() as session, session.begin():
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            stream.seek(0)
            repository = ClientPersistenceRepository(session)
            import_id = repository.start(source.name, digest)
            if import_id is None:
                return ClientPersistenceResult(
                    ValidationResult.model_validate(repository.previous_result(digest)), reused=True,
                )
            totals = dict.fromkeys(("total_rows", "valid_rows", "invalid_rows", "total_issues",
                                   "corrected_rows", "incomplete_rows"), 0)
            counters = {field: Counter() for field in ("issues_by_code", "corrections_by_field", "missing_by_field")}
            with closing(self._validator.process_csv(stream, chunk_size=chunk_size)) as batches:
                for batch in batches:
                    report = batch.report
                    for field in totals:
                        totals[field] += getattr(report, field)
                    counters["issues_by_code"].update(issue.code for issue in report.issues)
                    for field in ("corrections_by_field", "missing_by_field"):
                        counters[field].update(getattr(report, field))
                    rejected = {issue.row_index for issue in report.issues}
                    accepted = batch.dataframe.loc[~batch.dataframe.index.isin(rejected)]
                    repository.upsert(self._mapper.map(accepted, import_id))
            stream.seek(0)
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("Source CSV changed during processing; import rolled back.")
            summary = ClientValidationSummary(**totals, **{field: dict(value) for field, value in counters.items()})
            record = repository.finish(import_id, summary)
            return ClientPersistenceResult(ValidationResult.model_validate(record), reused=False)


def persist_clients_csv(source: str | Path, *, chunk_size: int = 50_000) -> ClientPersistenceResult:
    database = create_database()
    try:
        return ClientPersistenceService(database).import_csv(source, chunk_size=chunk_size)
    finally:
        database.close()
