from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.imports.schemas.client_corrections import ClientCorrections


class ClientValidationIssue(BaseModel):
    """Serializable description of an issue, preserving the received scalar value."""

    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, hide_input_in_errors=True
    )

    row_index: int | str = Field(description="Original DataFrame index, not a CSV line number.")
    field: str = Field(min_length=1)
    code: str = Field(min_length=1)
    value: str | int | float | bool | None = Field(repr=False)
    message: str = Field(min_length=1)


class ClientValidationReport(ClientCorrections):
    """Public validation result; one source row can have several issues."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    total_rows: int = Field(ge=0)
    valid_rows: int = Field(ge=0)
    invalid_rows: int = Field(ge=0)
    total_issues: int = Field(ge=0)
    issues: list[ClientValidationIssue] = Field(repr=False)

    @model_validator(mode="after")
    def check_counts(self) -> Self:
        if self.incomplete_rows > self.total_rows:
            raise ValueError("incomplete_rows cannot exceed total_rows.")
        if self.corrected_rows > self.total_rows:
            raise ValueError("corrected_rows cannot exceed total_rows.")
        if self.valid_rows + self.invalid_rows != self.total_rows:
            raise ValueError("Valid and invalid row counts must add up to total_rows.")
        if self.total_issues != len(self.issues):
            raise ValueError("total_issues must match the number of issues.")
        if self.invalid_rows != len({issue.row_index for issue in self.issues}):
            raise ValueError("invalid_rows must match the number of distinct rows with issues.")
        return self
