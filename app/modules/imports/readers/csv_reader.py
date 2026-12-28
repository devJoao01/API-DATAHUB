from collections.abc import Iterator
from pathlib import Path
from types import TracebackType
from typing import BinaryIO

import pandas as pd

from app.modules.imports.constants import DEFAULT_IMPORT_CHUNK_SIZE


class CsvReader:
    """Read CSV batches, owning local files and borrowing seekable binary streams."""

    def __init__(
        self,
        source: str | Path | BinaryIO,
        *,
        chunk_size: int = DEFAULT_IMPORT_CHUNK_SIZE,
    ) -> None:
        if type(chunk_size) is not int or chunk_size <= 0:
            raise ValueError("chunk_size must be a positive integer.")
        self._source = source
        self._chunk_size = chunk_size
        self._stream: BinaryIO | None = None
        self._owns_stream = isinstance(source, (str, Path))
        self._active_reader: pd.io.parsers.TextFileReader | None = None

    def __enter__(self) -> "CsvReader":
        if self._stream is not None:
            raise RuntimeError("CSV reader is already open.")
        stream = Path(self._source).open("rb") if self._owns_stream else self._source
        try:
            if not stream.seekable():
                raise ValueError("CSV source must be seekable for repeated reads.")
            if not isinstance(stream.read(0), bytes):
                raise ValueError("CSV source must be a binary stream.")
        except BaseException:
            if self._owns_stream:
                stream.close()
            raise
        self._stream = stream
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None,
        exc: BaseException | None, traceback: TracebackType | None,
    ) -> None:
        try:
            if self._active_reader is not None:
                self._active_reader.close()
        finally:
            self._active_reader = None
            if self._stream is not None and self._owns_stream:
                self._stream.close()
            self._stream = None

    def _available_stream(self) -> BinaryIO:
        if self._stream is None:
            raise RuntimeError("Use CsvReader inside a with block.")
        if self._active_reader is not None:
            raise RuntimeError("Finish or close the current chunk iterator first.")
        return self._stream

    def read_headers(self) -> list[str]:
        """Read the header from the beginning, restoring the stream position."""
        stream = self._available_stream()
        position = stream.tell()
        try:
            stream.seek(0)
            with pd.read_csv(
                stream, sep=";", encoding="utf-8-sig", iterator=True,
                dtype="string", keep_default_na=False,
            ) as reader:
                return reader.read(nrows=0).columns.tolist()
        finally:
            stream.seek(position)

    def rewind(self) -> None:
        self._available_stream().seek(0)

    def iter_chunks(self) -> Iterator[pd.DataFrame]:
        """Yield from the current position; close the iterator when stopping early."""
        stream = self._available_stream()
        with pd.read_csv(
            stream, sep=";", encoding="utf-8-sig", dtype="string",
            keep_default_na=False, chunksize=self._chunk_size,
        ) as reader:
            self._active_reader = reader
            try:
                yield from reader
            finally:
                if self._active_reader is reader:
                    self._active_reader = None
