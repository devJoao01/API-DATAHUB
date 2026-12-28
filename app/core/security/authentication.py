import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.settings import get_settings

bearer = HTTPBearer(
    scheme_name="AccessToken", auto_error=False,
    description="Shared access token configured by API_ACCESS_TOKEN.",
)


def _configured_access_token() -> bytes:
    """Load the shared token, rejecting missing or invalid server configuration."""
    expected = get_settings().api_access_token
    if len(expected) < 32 or not expected.isascii() or any(char.isspace() for char in expected):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        )
    return expected.encode("ascii")


def require_access_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    """Authenticate a shared service token; this does not identify individual users."""
    expected = _configured_access_token()
    if credentials is None or not secrets.compare_digest(
        credentials.credentials.encode("utf-8"), expected,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
