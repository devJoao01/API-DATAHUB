from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.clients import (
    ClientService,
    ClientValidationContext,
    ClientValidationReport,
    ProcessedClientBatch,
)
from app.modules.imports.constants import DEFAULT_IMPORT_CHUNK_SIZE
from app.modules.imports.readers.csv_reader import CsvReader


class ClientImportService:
    """Read client CSVs in two passes through the clients module's public service."""

    def __init__(self, clients: ClientService | None = None) -> None:
        self._clients = clients if clients is not None else ClientService()

    def validate_csv(
        self,
        source: str | Path | BinaryIO,
        *,
        chunk_size: int = DEFAULT_IMPORT_CHUNK_SIZE,
        reference_date: date | None = None,
    ) -> Iterator[ClientValidationReport]:
        """Prepare validation reports without database writes."""
        with closing(self.process_csv(source, chunk_size=chunk_size, reference_date=reference_date)) as batches:
            for batch in batches:
                yield batch.report

    def process_csv(
        self,
        source: str | Path | BinaryIO,
        *,
        chunk_size: int = DEFAULT_IMPORT_CHUNK_SIZE,
        reference_date: date | None = None,
    ) -> Iterator[ProcessedClientBatch]:
        """Yield prepared batches without persistence; close on early termination."""
        with self._open_reader(source, chunk_size, reference_date) as (reader, context, effective_date):
            with closing(reader.iter_chunks()) as chunks:
                for chunk in chunks:
                    yield self._clients.prepare_batch(chunk, reference_date=effective_date, context=context)

    def import_csv(
        self,
        source: str | Path | BinaryIO,
        session: Session,
        import_id: UUID,
        *,
        chunk_size: int = DEFAULT_IMPORT_CHUNK_SIZE,
        reference_date: date | None = None,
    ) -> Iterator[ClientValidationReport]:
        """Route each raw batch to clients, without confirming the transaction."""
        with self._open_reader(source, chunk_size, reference_date) as (reader, context, effective_date):
            with closing(reader.iter_chunks()) as chunks:
                for chunk in chunks:
                    yield self._clients.process_batch(
                        chunk, context, session, import_id, reference_date=effective_date,
                    )

    @contextmanager
    def _open_reader(
        self, source: str | Path | BinaryIO, chunk_size: int, reference_date: date | None,
    ) -> Iterator[tuple[CsvReader, ClientValidationContext, date]]:
        """Observe global keys once and rewind for the processing pass.

        Supplied binary streams remain caller-owned. Global key state grows with
        distinct IDs/documents; one reference date is used for the whole file.
        """
        effective_date = reference_date if reference_date is not None else date.today()
        context = self._clients.new_context()
        with CsvReader(source, chunk_size=chunk_size) as reader:
            self._clients.require_columns(reader.read_headers())
            reader.rewind()
            with closing(reader.iter_chunks()) as chunks:
                for chunk in chunks:
                    self._clients.observe_batch(chunk, context)
            context.finalize()
            reader.rewind()
            yield reader, context, effective_date
