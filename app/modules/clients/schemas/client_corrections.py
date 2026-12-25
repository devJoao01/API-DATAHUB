from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

MissingClientField = Literal["nome", "email", "renda_mensal", "data_cadastro"]


class ClientCorrections(BaseModel):
    """Rows changed by format normalization; changed rows may still be invalid."""

    model_config = ConfigDict(extra="forbid", strict=True)

    corrected_rows: int = Field(default=0, ge=0)
    corrections_by_field: dict[str, Annotated[int, Field(gt=0)]] = Field(default_factory=dict)

    incomplete_rows: int = Field(default=0, ge=0)
    missing_by_field: dict[MissingClientField, Annotated[int, Field(gt=0)]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_corrections(self) -> Self:
        counts = self.corrections_by_field.values()
        if not max(counts, default=0) <= self.corrected_rows <= sum(counts):
            raise ValueError("Correction counts must be consistent with corrected_rows.")
        missing = self.missing_by_field.values()
        if not max(missing, default=0) <= self.incomplete_rows <= sum(missing):
            raise ValueError("Missing field counts must be consistent with incomplete_rows.")
        return self
