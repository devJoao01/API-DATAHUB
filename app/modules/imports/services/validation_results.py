from app.database import create_database
from app.modules.clients.schemas.validation_summary import ClientValidationSummary
from app.modules.imports.repositories.validation_results import (
    ValidationResultRepository,
)
from app.modules.imports.schemas.validation_result import (
    ValidationResult,
)


def save_validation_result(summary: ClientValidationSummary) -> ValidationResult:
    """Persist a completed aggregate result in its own transaction."""
    database = create_database()
    try:
        with database.session() as session:
            record = ValidationResultRepository(session).add(summary)
            result = ValidationResult.model_validate(record)
            session.commit()
            return result
    finally:
        database.close()
