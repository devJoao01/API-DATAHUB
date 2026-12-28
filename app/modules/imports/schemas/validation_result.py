from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict

from app.modules.clients.schemas.validation_summary import ClientValidationSummary


class ValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    created_at: AwareDatetime
    clients: ClientValidationSummary
    movements_status: Literal["not_validated"] = "not_validated"
    clients_persisted: bool = False
    import_id: UUID | None = None
