from fastapi import FastAPI

app = FastAPI(title="API DATAHUB")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
