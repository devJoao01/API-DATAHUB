from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ClientPersistence(BaseModel):
    """Normalized client data ready for persistence, not a raw CSV row."""

    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, hide_input_in_errors=True
    )

    cliente_id: str = Field(min_length=1, pattern=r"\S")
    tipo_pessoa: Literal["PF", "PJ"]
    cpf_cnpj: str = Field(pattern=r"^(?:[0-9]{11}|[0-9]{14})$", repr=False)
    nome: str = Field(min_length=1, pattern=r"\S", repr=False)
    email: str | None = Field(default=None, min_length=1, repr=False)
    agencia: str = Field(pattern=r"^[0-9]{4}$")
    data_cadastro: date
    status: Literal["ATIVO", "INATIVO"]
    renda_mensal: Decimal = Field(ge=0, repr=False)
