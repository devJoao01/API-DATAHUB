from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict


class ImportAttemptResult(BaseModel):
    """Operational metadata only: no source rows, credentials or raw exceptions."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    content_sha256: str | None
    rules_version: str
    attempt_number: int
    status: Literal["RUNNING", "SUCCEEDED", "FAILED", "REUSED"]
    stage: str
    error_code: str | None
    started_at: AwareDatetime
    finished_at: AwareDatetime | None
    import_id: UUID | None
