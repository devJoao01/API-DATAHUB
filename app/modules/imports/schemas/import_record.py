from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.modules.imports.constants import RULES_VERSION


class ImportRecord(BaseModel):
    """Import tracking snapshot; counts represent committed rows and rejected rows."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    id: UUID
    source_name: str = Field(min_length=1, pattern=r"\S")
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    generation: int = Field(default=0, ge=0)
    rules_version: str = Field(default=RULES_VERSION, min_length=1)
    reprocess_of: UUID | None = None
    status: Literal["PENDING", "PROCESSING", "COMPLETED", "PARTIAL", "FAILED"]
    started_at: AwareDatetime
    finished_at: AwareDatetime | None = None
    total_rows: int = Field(ge=0)
    saved_rows: int = Field(default=0, ge=0)
    rejected_rows: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def check_progress(self) -> Self:
        processed = self.saved_rows + self.rejected_rows
        if processed > self.total_rows:
            raise ValueError("Saved and rejected counts cannot exceed total_rows.")
        terminal = self.status in {"COMPLETED", "PARTIAL", "FAILED"}
        if terminal != (self.finished_at is not None):
            raise ValueError("Only terminal imports must have finished_at.")
        if self.finished_at is not None and self.finished_at < self.started_at:
            raise ValueError("finished_at cannot precede started_at.")
        if self.status in {"COMPLETED", "PARTIAL"} and processed != self.total_rows:
            raise ValueError("Finished processing must account for every source row.")
        if self.status == "COMPLETED" and self.rejected_rows:
            raise ValueError("Imports with rejected rows must use PARTIAL status.")
        if self.status == "PARTIAL" and not self.rejected_rows:
            raise ValueError("PARTIAL status requires rejected rows.")
        return self
