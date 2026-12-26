from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

ClientField = Literal["cliente_id", "tipo_pessoa", "cpf_cnpj", "nome", "email", "agencia", "data_cadastro", "status", "renda_mensal"]
ClearField = Literal["email", "renda_mensal", "data_cadastro"]


class PendingResolution(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    corrections: dict[ClientField, str] = Field(default_factory=dict)
    clear_fields: list[ClearField] = Field(default_factory=list)

    @model_validator(mode="after")
    def distinct_operations(self) -> Self:
        if set(self.corrections) & set(self.clear_fields):
            raise ValueError("A field cannot be corrected and explicitly cleared together.")
        if len(set(self.clear_fields)) != len(self.clear_fields):
            raise ValueError("clear_fields must not contain duplicates.")
        return self


class PendingClientResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    import_id: UUID
    row_index: str
    source_data: dict[str, str | None]
    issues: list[dict]
    status: Literal["PENDING", "RESOLVED"]
    created_at: datetime
    resolved_at: datetime | None
    resolved_client_id: str | None
    corrected_data: dict | None


class PendingClientPage(BaseModel):
    items: list[PendingClientResult]
    total: int
    limit: int
    offset: int
