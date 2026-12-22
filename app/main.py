from fastapi import FastAPI

app = FastAPI(title="Plataforma de Gestão e Inteligência de Dados")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
