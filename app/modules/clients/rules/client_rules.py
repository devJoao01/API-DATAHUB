from collections.abc import Collection
from datetime import date
from decimal import Decimal

import pandas as pd


class ClientRules:
    """Evaluate prepared client columns and return masks on the source index."""

    def __init__(
        self,
        prepared: pd.DataFrame,
        *,
        reference_date: date | None = None,
        duplicate_ids: Collection[str] | None = None,
        conflicting_documents: Collection[str] | None = None,
    ) -> None:
        self._prepared = prepared
        self._reference_date = reference_date if reference_date is not None else date.today()
        self._duplicate_ids = duplicate_ids
        self._conflicting_documents = conflicting_documents

    def missing_id(self) -> pd.Series:
        return self._prepared["cliente_id"].eq("")

    def duplicate_id(self) -> pd.Series:
        identifiers = self._prepared["cliente_id"]
        if self._duplicate_ids is not None:
            return identifiers.isin(self._duplicate_ids)
        return identifiers.ne("") & identifiers.duplicated(keep=False)

    def invalid_person_type(self) -> pd.Series:
        return ~self._prepared["tipo_pessoa"].isin(["PF", "PJ"])

    def valid_document(self) -> pd.Series:
        """Check shape only, without validating CPF/CNPJ check digits."""
        person_type = self._prepared["tipo_pessoa"]
        documents = self._prepared["cpf_cnpj"]
        return (
            (person_type.eq("PF") & documents.str.fullmatch(r"[0-9]{11}"))
            | (person_type.eq("PJ") & documents.str.fullmatch(r"[0-9]{14}"))
        )

    def invalid_document(self) -> pd.Series:
        return self._prepared["cpf_cnpj"].eq("") | (
            self._prepared["tipo_pessoa"].isin(["PF", "PJ"]) & ~self.valid_document()
        )

    def conflicting_document(self) -> pd.Series:
        documents = self._prepared["cpf_cnpj"]
        identifiers = self._prepared["cliente_id"]
        eligible = self.valid_document() & identifiers.ne("")
        if self._conflicting_documents is not None:
            return eligible & documents.isin(self._conflicting_documents)
        pairs = pd.DataFrame({"document": documents, "identifier": identifiers})
        counts = pairs.loc[eligible].groupby("document")["identifier"].nunique()
        conflicts = counts.index[counts.gt(1)]
        return eligible & documents.isin(conflicts)

    def missing_name(self) -> pd.Series:
        return self._prepared["nome"].eq("")

    def invalid_email(self) -> pd.Series:
        """Check nonempty email syntax only, not address existence."""
        emails = self._prepared["email"]
        return emails.notna() & emails.ne("") & ~emails.str.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+")

    def invalid_agency(self) -> pd.Series:
        return ~self._prepared["agencia"].str.fullmatch(r"[0-9]{4}")

    def invalid_registration_date(self) -> pd.Series:
        """Require ISO dates between 2022-01-01 and the reference date."""
        values = self._prepared["data_cadastro"]
        iso_format = values.str.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
        dates = pd.to_datetime(values.where(iso_format), format="%Y-%m-%d", errors="coerce")
        return values.notna() & (
            dates.isna()
            | dates.lt(pd.Timestamp("2022-01-01"))
            | dates.gt(pd.Timestamp(self._reference_date))
        )

    def invalid_status(self) -> pd.Series:
        return ~self._prepared["status"].isin(["ATIVO", "INATIVO", "SUSPENSO"])

    def invalid_income(self) -> pd.Series:
        """Require nonnegative comma-decimal amounts without thousands separators."""
        values = self._prepared["renda_mensal"]
        monetary_format = values.str.fullmatch(r"-?[0-9]+(?:,[0-9]{1,2})?").fillna(False)
        negative = values.where(monetary_format, "0").map(
            lambda value: Decimal(value.replace(",", ".")) < 0
        )
        return values.notna() & (~monetary_format | negative)
