"""Public contracts and service of the clients module."""

from app.modules.clients.processing.client_context import ClientValidationContext
from app.modules.clients.schemas.client_validation import (
    ClientValidationIssue,
    ClientValidationReport,
)
from app.modules.clients.schemas.validation_summary import ClientValidationSummary
from app.modules.clients.services.client_service import (
    ClientService,
    ProcessedClientBatch,
)

__all__ = [
    "ClientService", "ClientValidationContext", "ClientValidationIssue",
    "ClientValidationReport", "ClientValidationSummary", "ProcessedClientBatch",
]
