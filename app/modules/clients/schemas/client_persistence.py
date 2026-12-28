from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.modules.clients.rules.domain_constants import (
    CLIENT_AGENCY_PATTERN,
    CLIENT_DOCUMENT_PERSISTENCE_PATTERN,
)
from app.modules.clients.schemas.client_corrections import MissingClientField


class ClientPersistence(BaseModel):
    """Normalized client data ready for persistence, not a raw CSV row."""

    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, hide_input_in_errors=True
    )

    cliente_id: str = Field(min_length=1, pattern=r"\S")
    tipo_pessoa: Literal["PF", "PJ"]
    cpf_cnpj: str = Field(pattern=CLIENT_DOCUMENT_PERSISTENCE_PATTERN, repr=False)
    nome: str = Field(min_length=1, pattern=r"\S", repr=False)
    email: EmailStr | None = Field(default=None, repr=False)
    agencia: str = Field(pattern=CLIENT_AGENCY_PATTERN)
    data_cadastro: date | None
    status: Literal["ATIVO", "INATIVO", "SUSPENSO"]
    renda_mensal: Decimal | None = Field(ge=0, repr=False)

    missing_fields: list[MissingClientField] = Field(default_factory=list)
