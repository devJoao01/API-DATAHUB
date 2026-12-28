from collections.abc import Iterable

import pandas as pd
import pandera.pandas as pa

from app.modules.clients.rules.email_validation import normalize_email

CLIENT_COLUMNS = (
    "cliente_id", "tipo_pessoa", "cpf_cnpj", "nome", "email", "agencia",
    "data_cadastro", "status", "renda_mensal",
)
CLIENT_KEY_COLUMNS = ("cliente_id", "tipo_pessoa", "cpf_cnpj")
CLIENT_NORMALIZED_SCHEMA = pa.DataFrameSchema(
    {
        column: pa.Column(pd.StringDtype(), nullable=False)
        for column in CLIENT_COLUMNS
    },
    strict=True,
    ordered=True,
)
CLIENT_KEYS_SCHEMA = pa.DataFrameSchema(
    {
        column: pa.Column(pd.StringDtype(), nullable=False)
        for column in CLIENT_KEY_COLUMNS
    },
    strict=True,
    ordered=True,
)


class ClientNormalizer:
    """Prepare comparison columns without modifying source values or indexes."""

    def require_columns(
        self, actual: Iterable[str], required: tuple[str, ...] = CLIENT_COLUMNS,
    ) -> None:
        missing = sorted(set(required) - set(actual))
        if missing:
            raise ValueError("Missing client columns: " + ", ".join(missing))

    def normalize(self, dataframe: pd.DataFrame) -> pd.DataFrame:
        return self._prepare(dataframe, CLIENT_COLUMNS)

    def normalize_keys(self, dataframe: pd.DataFrame) -> pd.DataFrame:
        return self._prepare(dataframe, CLIENT_KEY_COLUMNS)

    def _prepare(
        self, dataframe: pd.DataFrame, columns: tuple[str, ...]
    ) -> pd.DataFrame:
        self.require_columns(dataframe.columns, columns)
        prepared = dataframe.loc[:, list(columns)].astype("string").fillna("")
        for column in columns:
            prepared[column] = prepared[column].str.strip()
        if "email" in prepared:
            prepared["email"] = prepared["email"].map(
                lambda value: normalize_email(value) or value
            )
        prepared["tipo_pessoa"] = prepared["tipo_pessoa"].str.upper()
        if "status" in prepared:
            prepared["status"] = prepared["status"].str.upper()
        prepared["cpf_cnpj"] = prepared["cpf_cnpj"].str.replace(
            r"[.\-/\s]", "", regex=True
        )
        schema = CLIENT_NORMALIZED_SCHEMA if columns == CLIENT_COLUMNS else CLIENT_KEYS_SCHEMA
        return schema.validate(prepared)
