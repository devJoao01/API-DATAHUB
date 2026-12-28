from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.modules.clients.schemas.validation_summary import ClientValidationSummary
from app.modules.imports.models.validation_result import ValidationResultRecord


class ValidationResultRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, summary: ClientValidationSummary) -> ValidationResultRecord:
        record = ValidationResultRecord(id=uuid4(), clients=summary.model_dump())
        self._session.add(record)
        self._session.flush()
        return record

    def get(self, result_id: UUID) -> ValidationResultRecord | None:
        return self._session.get(ValidationResultRecord, result_id)
