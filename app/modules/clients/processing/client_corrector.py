from dataclasses import dataclass
from datetime import date

import pandas as pd

from app.modules.clients.processing.client_normalizer import ClientNormalizer
from app.modules.clients.rules.client_rules import ClientRules
from app.modules.clients.rules.domain_constants import (
    CLIENT_MISSING_NAME_PLACEHOLDER,
    CLIENT_OPTIONAL_FIELDS,
)


@dataclass
class ClientCorrectionResult:
    """Corrected batch and aggregate changes, without retaining source row values."""

    dataframe: pd.DataFrame
    corrected_rows: int
    corrections_by_field: dict[str, int]
    incomplete_rows: int
    missing_by_field: dict[str, int]


class ClientCorrector:
    """Apply approved format normalization to a copy, preserving rows and identifiers."""

    def __init__(self, normalizer: ClientNormalizer | None = None) -> None:
        self._normalizer = normalizer if normalizer is not None else ClientNormalizer()

    def correct(
        self, dataframe: pd.DataFrame, *, reference_date: date | None = None,
    ) -> ClientCorrectionResult:
        prepared = self._normalizer.normalize(dataframe)
        rules = ClientRules(prepared, reference_date=reference_date)
        missing = pd.DataFrame({
            "nome": prepared["nome"].isin(["", CLIENT_MISSING_NAME_PLACEHOLDER]),
            "email": prepared["email"].eq("") | rules.invalid_email(),
            "renda_mensal": prepared["renda_mensal"].eq("") | rules.invalid_income(),
            "data_cadastro": prepared["data_cadastro"].eq("") | rules.invalid_registration_date(),
        }, index=dataframe.index)
        prepared.loc[missing["nome"], "nome"] = CLIENT_MISSING_NAME_PLACEHOLDER
        for field in CLIENT_OPTIONAL_FIELDS:
            prepared.loc[missing[field], field] = pd.NA
        received = dataframe.loc[:, prepared.columns].astype("string")
        changed = received.fillna("").ne(prepared.fillna("")) | received.isna().ne(prepared.isna())
        counts = changed.sum()
        corrected = dataframe.copy(deep=True)
        for field in prepared.columns:
            corrected[field] = prepared[field]
        corrected["missing_fields"] = [
            [field for field, absent in zip(missing.columns, row, strict=True) if absent]
            for row in missing.itertuples(index=False, name=None)
        ]
        missing_counts = missing.sum()
        return ClientCorrectionResult(
            dataframe=corrected,
            corrected_rows=int(changed.any(axis=1).sum()),
            corrections_by_field={field: int(count) for field, count in counts.items() if count},
            incomplete_rows=int(missing.any(axis=1).sum()),
            missing_by_field={field: int(count) for field, count in missing_counts.items() if count},
        )
