from fastapi import FastAPI

from app.core.logging_config import configure_logging
from app.modules.health import router as health_router

configure_logging()

app = FastAPI(title="API DATAHUB")
app.include_router(health_router)
