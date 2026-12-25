from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import BinaryIO

import pandas as pd

from app.modules.imports.processing.client_context import ClientValidationContext
from app.modules.imports.processing.client_corrector import (
    ClientCorrectionResult,
    ClientCorrector,
)
from app.modules.imports.processing.client_normalizer import (
    CLIENT_COLUMNS,
    ClientNormalizer,
)
from app.modules.imports.readers.csv_reader import CsvReader
from app.modules.imports.rules.client_rules import ClientRules
from app.modules.imports.schemas.client_validation import ClientValidationReport


@dataclass
class ProcessedClientBatch:
    dataframe: pd.DataFrame
    report: ClientValidationReport


class ClientImportService:
    """Coordinate CSV input, prepared comparisons, rules and result contracts."""

    def __init__(self, normalizer: ClientNormalizer | None = None) -> None:
        self._normalizer = normalizer if normalizer is not None else ClientNormalizer()
        self._corrector = ClientCorrector(self._normalizer)

    def validate(
        self, dataframe: pd.DataFrame, *, reference_date: date | None = None,
        context: ClientValidationContext | None = None,
    ) -> ClientValidationReport:
        if not dataframe.index.is_unique:
            raise ValueError("Client validation reports require a unique DataFrame index.")

        prepared = self._normalizer.normalize(dataframe)
        return self._evaluate(dataframe, prepared, reference_date=reference_date, context=context)

    def correct_and_validate(
        self, dataframe: pd.DataFrame, *, reference_date: date | None = None,
        context: ClientValidationContext | None = None,
    ) -> ClientValidationReport:
        """Apply the approved incomplete-data policy before final validation."""
        if not dataframe.index.is_unique:
            raise ValueError("Client validation reports require a unique DataFrame index.")
        correction = self._corrector.correct(dataframe, reference_date=reference_date)
        return self._evaluate(
            dataframe, correction.dataframe, reference_date=reference_date,
            context=context, correction=correction,
        )

    def _evaluate(
        self, dataframe: pd.DataFrame, prepared: pd.DataFrame, *,
        reference_date: date | None, context: ClientValidationContext | None,
        correction: ClientCorrectionResult | None = None,
    ) -> ClientValidationReport:
        rules = ClientRules(
            prepared, reference_date=reference_date,
            duplicate_ids=context.duplicate_ids if context is not None else None,
            conflicting_documents=context.conflicting_documents if context is not None else None,
        )
        return self._build_report(dataframe, rules, correction)

    def validate_csv(
        self, source: str | Path | BinaryIO, *, chunk_size: int = 50_000,
        reference_date: date | None = None,
    ) -> Iterator[ClientValidationReport]:
        """Yield validation reports without persisting clients."""
        with closing(self.process_csv(source, chunk_size=chunk_size, reference_date=reference_date)) as batches:
            for batch in batches:
                yield batch.report

    def process_csv(
        self, source: str | Path | BinaryIO, *, chunk_size: int = 50_000,
        reference_date: date | None = None,
    ) -> Iterator[ProcessedClientBatch]:
        """Yield corrected batches and reports using two passes over a seekable source.

        The reader owns paths it opens; a supplied binary stream remains owned
        by the caller. Close this iterator on early termination. Global key
        state grows with distinct keys, while rows/issues are processed per batch.
        This method does not persist or approve records.
        """
        effective_date = reference_date if reference_date is not None else date.today()
        context = ClientValidationContext()
        with CsvReader(source, chunk_size=chunk_size) as reader:
            self._require_columns(reader.read_headers())
            reader.rewind()
            with closing(reader.iter_chunks()) as chunks:
                for chunk in chunks:
                    prepared = self._normalizer.normalize_keys(chunk)
                    rules = ClientRules(prepared)
                    identifiers = prepared["cliente_id"]
                    eligible = rules.valid_document() & identifiers.ne("")
                    pairs = prepared.loc[eligible, ["cpf_cnpj", "cliente_id"]].rename(
                        columns={"cpf_cnpj": "document", "cliente_id": "identifier"}
                    )
                    context.observe(identifiers[identifiers.ne("")], pairs)
            context.finalize()
            reader.rewind()
            with closing(reader.iter_chunks()) as chunks:
                for chunk in chunks:
                    correction = self._corrector.correct(chunk, reference_date=effective_date)
                    report = self._evaluate(
                        chunk, correction.dataframe, reference_date=effective_date,
                        context=context, correction=correction,
                    )
                    yield ProcessedClientBatch(correction.dataframe, report)

    def _require_columns(self, columns: list[str]) -> None:
        missing = sorted(set(CLIENT_COLUMNS) - set(columns))
        if missing:
            raise ValueError("Missing client columns: " + ", ".join(missing))

    def _build_report(
        self, dataframe: pd.DataFrame, rules: ClientRules, correction: ClientCorrectionResult | None,
    ) -> ClientValidationReport:
        checks = (
            ("cliente_id", "required_id", "Client ID is required.", rules.missing_id),
            ("cliente_id", "duplicate_id", "Client ID must be unique.", rules.duplicate_id),
            ("tipo_pessoa", "invalid_person_type", "Expected PF or PJ.", rules.invalid_person_type),
            ("cpf_cnpj", "invalid_document", "Expected 11 digits for PF or 14 for PJ.", rules.invalid_document),
            ("cpf_cnpj", "conflicting_document", "Document belongs to different client IDs.", rules.conflicting_document),
            ("nome", "required_name", "Client name is required.", rules.missing_name),
            ("email", "invalid_email", "Email format is invalid.", rules.invalid_email),
            ("agencia", "invalid_agency", "Agency must contain four digits.", rules.invalid_agency),
            ("status", "invalid_status", "Expected ATIVO, INATIVO or SUSPENSO.", rules.invalid_status),
            ("renda_mensal", "invalid_income", "Income must be a nonnegative comma-decimal amount.", rules.invalid_income),
            ("data_cadastro", "invalid_registration_date", "Registration date must be valid ISO format within the allowed period.", rules.invalid_registration_date),
        )
        issues = []
        invalid_rows = pd.Series(False, index=dataframe.index)
        for field, code, message, check in checks:
            mask = check()
            invalid_rows |= mask
            for index, value in dataframe.loc[mask, field].items():
                issues.append({
                    "row_index": index, "field": field, "code": code,
                    "value": None if pd.isna(value) else value, "message": message,
                })

        invalid_count = int(invalid_rows.sum())
        return ClientValidationReport.model_validate({
            "corrected_rows": correction.corrected_rows if correction else 0,
            "corrections_by_field": correction.corrections_by_field if correction else {},
            "incomplete_rows": correction.incomplete_rows if correction else 0,
            "missing_by_field": correction.missing_by_field if correction else {},
            "total_rows": len(dataframe),
            "valid_rows": len(dataframe) - invalid_count,
            "invalid_rows": invalid_count,
            "total_issues": len(issues),
            "issues": issues,
        })
