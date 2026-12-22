import asyncio

import pytest
from fastapi import Depends, FastAPI, HTTPException
from starlette.requests import Request

from app.core.security.authentication import bearer, require_access_token

TOKEN = "a" * 48


def authenticate(header: str | None) -> None:
    headers = [] if header is None else [(b"authorization", header.encode("utf-8"))]
    request = Request({"type": "http", "headers": headers})
    credentials = asyncio.run(bearer(request))
    require_access_token(credentials)


def test_valid_bearer_is_accepted(monkeypatch) -> None:
    monkeypatch.setenv("API_ACCESS_TOKEN", TOKEN)
    authenticate(f"Bearer {TOKEN}")
    authenticate(f"bearer {TOKEN}")


@pytest.mark.parametrize("header", [None, "Basic abc", "Bearer", "Bearer wrong", "Bearer inválido"])
def test_invalid_credentials_are_rejected(monkeypatch, header) -> None:
    monkeypatch.setenv("API_ACCESS_TOKEN", TOKEN)
    with pytest.raises(HTTPException) as error:
        authenticate(header)
    assert error.value.status_code == 401
    assert error.value.headers == {"WWW-Authenticate": "Bearer"}
    assert TOKEN not in error.value.detail


@pytest.mark.parametrize("configured", [None, "", "short", "a" * 32 + " ", "á" * 32])
def test_missing_or_invalid_configuration_fails_closed(monkeypatch, configured) -> None:
    if configured is None:
        monkeypatch.delenv("API_ACCESS_TOKEN", raising=False)
    else:
        monkeypatch.setenv("API_ACCESS_TOKEN", configured)
    with pytest.raises(HTTPException) as error:
        authenticate(f"Bearer {TOKEN}")
    assert error.value.status_code == 503


def test_dependency_registers_bearer_security_in_openapi() -> None:
    app = FastAPI()

    @app.get("/protected", dependencies=[Depends(require_access_token)])
    def protected() -> dict:
        return {"ok": True}

    schema = app.openapi()
    assert schema["components"]["securitySchemes"]["AccessToken"]["scheme"] == "bearer"
    assert schema["paths"]["/protected"]["get"]["security"] == [{"AccessToken": []}]


@pytest.mark.parametrize(("configured", "authorization", "expected_status"), [
    (TOKEN, f"Bearer {TOKEN}", 200),
    (TOKEN, None, 401),
    (TOKEN, "Basic abc", 401),
    (TOKEN, "Bearer wrong", 401),
    ("", f"Bearer {TOKEN}", 503),
])
def test_authentication_through_fastapi_dependencies(
    monkeypatch, configured, authorization, expected_status,
) -> None:
    monkeypatch.setenv("API_ACCESS_TOKEN", configured)
    app = FastAPI()
    reached = []

    @app.get("/protected", dependencies=[Depends(require_access_token)])
    def protected() -> dict:
        reached.append(True)
        return {"ok": True}

    async def request() -> list[dict]:
        messages = []
        headers = [] if authorization is None else [
            (b"authorization", authorization.encode("ascii")),
        ]
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "GET", "scheme": "http", "path": "/protected",
            "raw_path": b"/protected", "query_string": b"", "headers": headers,
            "client": ("127.0.0.1", 1234), "server": ("testserver", 80),
            "root_path": "",
        }

        async def receive() -> dict:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict) -> None:
            messages.append(message)

        await app(scope, receive, send)
        return messages

    messages = asyncio.run(request())
    response = next(message for message in messages if message["type"] == "http.response.start")
    assert response["status"] == expected_status
    assert bool(reached) == (expected_status == 200)
    if expected_status == 401:
        assert dict(response["headers"])[b"www-authenticate"] == b"Bearer"
    body = b"".join(message.get("body", b"") for message in messages)
    assert TOKEN.encode() not in body
