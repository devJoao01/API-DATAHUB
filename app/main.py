from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from app.core.logging.log_redaction import create_redacting_formatter
from app.core.logging.logging_config import configure_logging
from app.database import create_database
from app.modules.clients.routes import router as clients_router
from app.modules.health import router as health_router
from app.modules.imports.routes import router as imports_router

configure_logging(create_redacting_formatter)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    database = create_database()
    application.state.database = database
    try:
        yield
    finally:
        await run_in_threadpool(database.close)


app = FastAPI(title="API DATAHUB", lifespan=lifespan)
app.include_router(health_router)

app.include_router(imports_router)

app.include_router(clients_router)
