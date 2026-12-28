from datetime import date
from decimal import Decimal
from uuid import UUID

import pandas as pd

from app.modules.clients.rules.domain_constants import CLIENT_OPTIONAL_FIELDS
from app.modules.clients.schemas.client_persistence import ClientPersistence


class ClientPersistenceMapper:
    """Convert accepted, corrected rows into typed database payloads."""

    def map(self, dataframe: pd.DataFrame, import_id: UUID) -> list[dict]:
        columns = list(ClientPersistence.model_fields)
        clients = []
        for values in dataframe.loc[:, columns].to_dict(orient="records"):
            for field in CLIENT_OPTIONAL_FIELDS:
                if pd.isna(values[field]):
                    values[field] = None
            if values["data_cadastro"] is not None:
                values["data_cadastro"] = date.fromisoformat(values["data_cadastro"])
            if values["renda_mensal"] is not None:
                values["renda_mensal"] = Decimal(values["renda_mensal"].replace(",", "."))
            client = ClientPersistence.model_validate(values).model_dump()
            clients.append({**client, "import_id": import_id})
        return clients
