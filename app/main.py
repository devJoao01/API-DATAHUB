from fastapi import FastAPI

from app.modules.health import router as health_router

app = FastAPI(title="API DATAHUB")
app.include_router(health_router)
