"""Shared EmailStr validation and normalization for client records."""

from pydantic import EmailStr, TypeAdapter, ValidationError

EMAIL_ADAPTER = TypeAdapter(EmailStr)


def normalize_email(value: str) -> str | None:
    """Return Pydantic's normalized email, or None when the value is invalid."""
    try:
        return str(EMAIL_ADAPTER.validate_python(value))
    except ValidationError:
        return None
