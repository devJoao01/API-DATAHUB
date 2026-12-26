"""HTTP interface for imports."""
from fastapi import APIRouter

from app.modules.imports.routes.attempts import router as attempts_router
from app.modules.imports.routes.validation_results import router as validations_router

router = APIRouter()
router.include_router(validations_router)
router.include_router(attempts_router)

__all__ = ["router"]
