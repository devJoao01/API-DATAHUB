from playwright.sync_api import APIRequestContext


def test_health(api_request: APIRequestContext) -> None:
    response = api_request.get("/health")

    assert response.status == 200
    assert (
        response.headers.get("content-type", "").split(";", 1)[0].strip()
        == "application/json"
    )
    assert response.json() == {"status": "ok"}


def test_readiness(api_request: APIRequestContext) -> None:
    response = api_request.get("/ready")

    assert response.status == 200
    assert (
        response.headers.get("content-type", "").split(";", 1)[0].strip()
        == "application/json"
    )
    assert response.json() == {"status": "ready"}
