from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security.authentication import require_access_token
from app.database import get_session
from app.modules.imports.repositories.validation_results import (
    ValidationResultRepository,
)
from app.modules.imports.schemas.validation_result import ValidationResult

router = APIRouter(
    prefix="/imports/validations", tags=["Imports"],
    dependencies=[Depends(require_access_token)],
)


@router.get("/{result_id}", response_model=ValidationResult)
def get_validation_result(
    result_id: UUID, session: Annotated[Session, Depends(get_session)],
) -> ValidationResult:
    record = ValidationResultRepository(session).get(result_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Validation result not found.")
    return ValidationResult.model_validate(record)
