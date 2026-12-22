from fastapi import FastAPI

from app.core.log_redaction import create_redacting_formatter
from app.core.logging_config import configure_logging
from app.modules.health import router as health_router

configure_logging(create_redacting_formatter)

app = FastAPI(title="API DATAHUB")
app.include_router(health_router)
