import pandas as pd

CLIENT_COLUMNS = (
    "cliente_id", "tipo_pessoa", "cpf_cnpj", "nome", "email", "agencia",
    "data_cadastro", "status", "renda_mensal",
)
CLIENT_KEY_COLUMNS = ("cliente_id", "tipo_pessoa", "cpf_cnpj")


class ClientNormalizer:
    """Prepare comparison columns without modifying source values or indexes."""

    def normalize(self, dataframe: pd.DataFrame) -> pd.DataFrame:
        return self._prepare(dataframe, CLIENT_COLUMNS)

    def normalize_keys(self, dataframe: pd.DataFrame) -> pd.DataFrame:
        return self._prepare(dataframe, CLIENT_KEY_COLUMNS)

    def _prepare(
        self, dataframe: pd.DataFrame, columns: tuple[str, ...]
    ) -> pd.DataFrame:
        missing_columns = sorted(set(columns) - set(dataframe.columns))
        if missing_columns:
            raise ValueError("Missing client columns: " + ", ".join(missing_columns))
        prepared = dataframe.loc[:, list(columns)].astype("string").fillna("")
        for column in columns:
            prepared[column] = prepared[column].str.strip()
        prepared["tipo_pessoa"] = prepared["tipo_pessoa"].str.upper()
        if "status" in prepared:
            prepared["status"] = prepared["status"].str.upper()
        prepared["cpf_cnpj"] = prepared["cpf_cnpj"].str.replace(
            r"[.\-/\s]", "", regex=True
        )
        return prepared
