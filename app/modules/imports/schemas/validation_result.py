from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.modules.imports.schemas.client_corrections import ClientCorrections


class ClientValidationSummary(ClientCorrections):
    model_config = ConfigDict(extra="forbid", strict=True)

    total_rows: int = Field(ge=0)
    valid_rows: int = Field(ge=0)
    invalid_rows: int = Field(ge=0)
    total_issues: int = Field(ge=0)
    issues_by_code: dict[str, Annotated[int, Field(gt=0)]]

    @model_validator(mode="after")
    def check_counts(self) -> Self:
        if self.incomplete_rows > self.total_rows:
            raise ValueError("incomplete_rows cannot exceed total_rows.")
        if self.corrected_rows > self.total_rows:
            raise ValueError("corrected_rows cannot exceed total_rows.")
        if self.valid_rows + self.invalid_rows != self.total_rows:
            raise ValueError("Row counts must add up to total_rows.")
        if sum(self.issues_by_code.values()) != self.total_issues:
            raise ValueError("Issue counts must add up to total_issues.")
        if self.total_issues < self.invalid_rows or (self.invalid_rows == 0 and self.total_issues):
            raise ValueError("Issue counts must be consistent with invalid_rows.")
        return self


class ValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    created_at: AwareDatetime
    clients: ClientValidationSummary
    movements_status: Literal["not_validated"] = "not_validated"
    clients_persisted: bool = False
    import_id: UUID | None = None
