import io
import logging

import pytest

from app.core.logging.log_redaction import (
    MASK,
    RedactingFormatter,
    create_redacting_formatter,
    redact,
)
from app.core.logging.logging_config import configure_logging


@pytest.mark.parametrize(
    ("message", "secret"),
    [
        ('{"password": "example-password", "count": 2}', "example-password"),
        ("{'headers': {'Authorization': 'Bearer sample-token'}}", "sample-token"),
        ('{"refresh_token": "sample-refresh"}', "sample-refresh"),
        ('{"client_secret": "sample-client-secret"}', "sample-client-secret"),
        ('{"api_key": "sample-api-key"}', "sample-api-key"),
        ('{"senha": "two words"}', "two words"),
        ('{"password": "escaped\\\"value"}', "escaped"),
        ("DB_PASSWORD=sample-db-password", "sample-db-password"),
        ("Authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
        ("Bearer sample-bearer-token", "sample-bearer-token"),
        ("Cookie: session=sample-session; other=sample-other", "sample-other"),
        ("User person@example.com", "person@example.com"),
        ("CPF 123.456.789-00", "123.456.789-00"),
        ("CPF 12345678900", "12345678900"),
        ("CNPJ 12.345.678/0001-90", "12.345.678/0001-90"),
        ("CNPJ 12345678000190", "12345678000190"),
        ("postgresql+psycopg://user:sample-db-password@postgres/db", "sample-db-password"),
    ],
)
def test_redacts_sensitive_values(message: str, secret: str) -> None:
    result = redact(message)

    assert secret not in result
    assert MASK in result


def test_preserves_ordinary_log_message() -> None:
    message = "INFO import completed: rows=42 duration=0.25 status=200"

    assert redact(message) == message


def test_formats_arguments_without_mutating_the_original_record() -> None:
    record = logging.LogRecord("app", logging.INFO, __file__, 1, "password=%s count=%d", ("example-password", 2), None)

    output = RedactingFormatter().format(record)

    assert "example-password" not in output
    assert record.args == ("example-password", 2)


def test_masks_tracebacks_and_preserves_error_type() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(RedactingFormatter())
    logger = logging.Logger("test.traceback")
    logger.addHandler(handler)

    secret = "example-exception-secret"
    try:
        raise ValueError(f"password={secret}")
    except ValueError:
        logger.exception("Operation failed")

    output = stream.getvalue()
    assert "example-exception-secret" not in output
    assert "ValueError" in output
    assert "Traceback" in output


def test_masks_extra_fields_in_custom_formatters() -> None:
    record = logging.makeLogRecord({"msg": "Request", "password": "example-extra-secret"})
    formatter = RedactingFormatter(logging.Formatter("%(message)s %(password)s"))

    assert formatter.format(record) == "Request ***"
    assert record.password == "example-extra-secret"


def test_masks_access_query_without_mutating_record() -> None:
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1234", "GET", "/health?custom=sample-query-secret", "1.1", 200), None,
    )

    output = RedactingFormatter().format(record)

    assert "sample-query-secret" not in output
    assert "/health?***" in output
    assert "200" in output
    assert record.args[2].endswith("sample-query-secret")


def test_configuration_wraps_handlers_once_and_masks_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_PASSWORD", "sample secret/@")
    handlers = []
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        handler = logging.StreamHandler(io.StringIO())
        monkeypatch.setattr(logging.getLogger(name), "handlers", [handler])
        handlers.append(handler)

    configure_logging(create_redacting_formatter)
    formatters = [handler.formatter for handler in handlers]
    configure_logging(create_redacting_formatter)

    for handler, formatter in zip(handlers, formatters, strict=True):
        assert handler.formatter is formatter
        record = logging.makeLogRecord({"name": "app", "levelname": "WARNING", "msg": "Failure sample secret/@ or sample%20secret%2F%40 or sample+secret%2F%40"})
        output = handler.format(record)
        assert output == "WARNING app Failure *** or *** or ***"


def test_logging_configuration_accepts_a_different_formatter(monkeypatch: pytest.MonkeyPatch) -> None:
    handler = logging.StreamHandler(io.StringIO())
    monkeypatch.setattr(logging.getLogger(), "handlers", [handler])
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        monkeypatch.setattr(logging.getLogger(name), "handlers", [])

    configure_logging(lambda previous: logging.Formatter("CUSTOM %(message)s"))

    record = logging.makeLogRecord({"msg": "Operation completed"})
    assert handler.format(record) == "CUSTOM Operation completed"
