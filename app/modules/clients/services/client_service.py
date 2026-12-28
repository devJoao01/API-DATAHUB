from dataclasses import dataclass
from datetime import date
from uuid import UUID

import pandas as pd
from sqlalchemy.orm import Session

from app.modules.clients.processing.client_context import ClientValidationContext
from app.modules.clients.processing.client_corrector import (
    ClientCorrectionResult,
    ClientCorrector,
)
from app.modules.clients.processing.client_mapper import ClientPersistenceMapper
from app.modules.clients.processing.client_normalizer import (
    CLIENT_COLUMNS,
    ClientNormalizer,
)
from app.modules.clients.processing.pending_client_mapper import PendingClientMapper
from app.modules.clients.repositories.clients import ClientRepository
from app.modules.clients.repositories.pending_clients import PendingClientRepository
from app.modules.clients.rules.client_rules import ClientRules
from app.modules.clients.rules.domain_constants import (
    CLIENT_AGENCY_EXPECTED_MESSAGE,
    CLIENT_DOCUMENT_EXPECTED_MESSAGE,
    CLIENT_PERSON_TYPE_EXPECTED_MESSAGE,
    CLIENT_STATUS_EXPECTED_MESSAGE,
)
from app.modules.clients.schemas.client_validation import (
    ClientValidationIssue,
    ClientValidationReport,
)


@dataclass
class ProcessedClientBatch:
    dataframe: pd.DataFrame
    report: ClientValidationReport


class ClientService:
    """Own client preparation, validation and persistence without committing transactions."""

    def __init__(self, normalizer: ClientNormalizer | None = None) -> None:
        self._normalizer = normalizer if normalizer is not None else ClientNormalizer()
        self._corrector = ClientCorrector(self._normalizer)
        self._mapper = ClientPersistenceMapper()
        self._pending_mapper = PendingClientMapper()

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
        return self.prepare_batch(dataframe, reference_date=reference_date, context=context).report

    def require_columns(self, columns: list[str]) -> None:
        self._normalizer.require_columns(columns, CLIENT_COLUMNS)

    def new_context(self) -> ClientValidationContext:
        return ClientValidationContext()

    def observe_batch(self, dataframe: pd.DataFrame, context: ClientValidationContext) -> None:
        """Collect client key conflicts during the first pass over an import."""
        prepared = self._normalizer.normalize_keys(dataframe)
        identifiers = prepared["cliente_id"]
        eligible = ClientRules(prepared).valid_document() & identifiers.ne("")
        pairs = prepared.loc[eligible, ["cpf_cnpj", "cliente_id"]].rename(
            columns={"cpf_cnpj": "document", "cliente_id": "identifier"},
        )
        context.observe(identifiers[identifiers.ne("")], pairs)

    def prepare_batch(
        self, dataframe: pd.DataFrame, *, reference_date: date | None = None,
        context: ClientValidationContext | None = None,
    ) -> ProcessedClientBatch:
        if not dataframe.index.is_unique:
            raise ValueError("Client validation reports require a unique DataFrame index.")
        correction = self._corrector.correct(dataframe, reference_date=reference_date)
        report = self._evaluate(
            dataframe, correction.dataframe, reference_date=reference_date,
            context=context, correction=correction,
        )
        return ProcessedClientBatch(correction.dataframe, report)

    def process_batch(
        self, dataframe: pd.DataFrame, context: ClientValidationContext,
        session: Session, import_id: UUID, *, reference_date: date | None = None,
    ) -> ClientValidationReport:
        """Prepare, validate and route one batch; the caller owns commit/rollback.

        Pending rows retain the received values, before normalization or correction.
        Only rows rejected by the final business rules become pending records.
        """
        batch = self.prepare_batch(dataframe, reference_date=reference_date, context=context)
        self.validate_against_database(batch, dataframe, session)
        rejected = {issue.row_index for issue in batch.report.issues}
        accepted = batch.dataframe.loc[~batch.dataframe.index.isin(rejected)]
        ClientRepository(session).upsert(self._mapper.map(accepted, import_id))
        PendingClientRepository(session).add_many(
            self._pending_mapper.map(dataframe, batch.report, import_id),
        )
        return batch.report

    def validate_against_database(
        self, batch: ProcessedClientBatch, source: pd.DataFrame, session: Session,
    ) -> None:
        """Reject documents already associated with another persisted client."""
        repository = ClientRepository(session)
        repository.lock_writes()
        eligible = ClientRules(batch.dataframe).valid_document()
        rows = batch.dataframe.loc[eligible, ["cpf_cnpj", "cliente_id"]]
        owners = repository.document_owners(rows["cpf_cnpj"].unique().tolist())
        issues = list(batch.report.issues)
        reported = {(issue.row_index, issue.code) for issue in issues}
        for index, row in rows.iterrows():
            if owners.get(row["cpf_cnpj"], set()) - {row["cliente_id"]}:
                if (index, "conflicting_document") not in reported:
                    value = source.loc[index, "cpf_cnpj"]
                    issues.append(ClientValidationIssue(
                        row_index=index, field="cpf_cnpj", code="conflicting_document",
                        value=None if pd.isna(value) else str(value),
                        message="Document belongs to another persisted client.",
                    ))
        invalid = len({issue.row_index for issue in issues})
        payload = batch.report.model_dump()
        payload.update(issues=[issue.model_dump() for issue in issues],
                       total_issues=len(issues), invalid_rows=invalid,
                       valid_rows=batch.report.total_rows - invalid)
        batch.report = ClientValidationReport.model_validate(payload)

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

    def _build_report(
        self, dataframe: pd.DataFrame, rules: ClientRules, correction: ClientCorrectionResult | None,
    ) -> ClientValidationReport:
        checks = (
            ("cliente_id", "required_id", "Client ID is required.", rules.missing_id),
            ("cliente_id", "duplicate_id", "Client ID must be unique.", rules.duplicate_id),
            ("tipo_pessoa", "invalid_person_type", CLIENT_PERSON_TYPE_EXPECTED_MESSAGE, rules.invalid_person_type),
            ("cpf_cnpj", "invalid_document", CLIENT_DOCUMENT_EXPECTED_MESSAGE, rules.invalid_document),
            ("cpf_cnpj", "conflicting_document", "Document belongs to different client IDs.", rules.conflicting_document),
            ("nome", "required_name", "Client name is required.", rules.missing_name),
            ("email", "invalid_email", "Email format is invalid.", rules.invalid_email),
            ("agencia", "invalid_agency", CLIENT_AGENCY_EXPECTED_MESSAGE, rules.invalid_agency),
            ("status", "invalid_status", CLIENT_STATUS_EXPECTED_MESSAGE, rules.invalid_status),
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
