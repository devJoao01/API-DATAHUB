from collections.abc import Iterator
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import BinaryIO

from app.modules.clients import (
    ClientService,
    ClientValidationReport,
    ProcessedClientBatch,
)
from app.modules.imports.readers.csv_reader import CsvReader


class ClientImportService:
    """Read client CSVs in two passes through the clients module's public service."""

    def __init__(self, clients: ClientService | None = None) -> None:
        self._clients = clients if clients is not None else ClientService()

    def validate_csv(
        self, source: str | Path | BinaryIO, *, chunk_size: int = 50_000,
        reference_date: date | None = None,
    ) -> Iterator[ClientValidationReport]:
        with closing(self.process_csv(source, chunk_size=chunk_size, reference_date=reference_date)) as batches:
            for batch in batches:
                yield batch.report

    def process_csv(
        self, source: str | Path | BinaryIO, *, chunk_size: int = 50_000,
        reference_date: date | None = None,
    ) -> Iterator[ProcessedClientBatch]:
        """Observe global keys, then prepare batches while preserving source indexes.

        Caller-supplied streams remain caller-owned. Close the iterator on early
        termination. Global key state grows with distinct IDs/documents.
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
            with closing(reader.iter_chunks()) as chunks:
                for chunk in chunks:
                    yield self._clients.prepare_batch(chunk, reference_date=effective_date, context=context)
