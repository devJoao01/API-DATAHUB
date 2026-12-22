import logging
import os
import re
from urllib.parse import quote, quote_plus

MASK = "***"
SENSITIVE_NAME = re.compile(
    r"(?:\w+[_-])*(?:password|passwd|pwd|senha|token|secret|api[_-]?key|"
    r"authorization|cookie|set-cookie|session[_-]?id|cpf|cnpj|e-?mail)",
    re.IGNORECASE,
)
SENSITIVE_FIELD = re.compile(
    r"(?<![\w-])(?P<prefix>[\"']?" + SENSITIVE_NAME.pattern
    + r"[\"']?\s*[:=]\s*)"
    + r'''(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\r\n}\]]+)''',
    re.IGNORECASE,
)
AUTHORIZATION = re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
URL_PASSWORD = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s/:@]+:)[^\s/@]+(?=@)", re.IGNORECASE)
EMAIL = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
DOCUMENT = re.compile(
    r"(?<!\d)(?:\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}|\d{3}\.?\d{3}\.?\d{3}-?\d{2})(?!\d)"
)


def redact(message: str, secrets: tuple[str, ...] = ()) -> str:
    for secret in secrets:
        message = message.replace(secret, MASK)
    message = URL_PASSWORD.sub(lambda match: match.group(1) + MASK, message)
    message = SENSITIVE_FIELD.sub(lambda match: match.group("prefix") + MASK, message)
    message = AUTHORIZATION.sub(MASK, message)
    message = EMAIL.sub(MASK, message)
    return DOCUMENT.sub(MASK, message)


class RedactingFormatter(logging.Formatter):
    """Mask the final output, including interpolated arguments and tracebacks."""

    def __init__(
        self,
        formatter: logging.Formatter | None = None,
        secrets: tuple[str, ...] = (),
    ) -> None:
        super().__init__()
        self.formatter = formatter or logging.Formatter("%(levelname)s %(name)s %(message)s")
        self.secrets = secrets

    def format(self, record: logging.LogRecord) -> str:
        safe_record = logging.makeLogRecord(record.__dict__.copy())
        for name in safe_record.__dict__:
            if SENSITIVE_NAME.fullmatch(name):
                setattr(safe_record, name, MASK)
        if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) == 5:
            client, method, path, version, status = record.args
            if isinstance(path, str) and "?" in path:
                path = path.split("?", 1)[0] + "?" + MASK
            safe_record.args = (client, method, path, version, status)
        return redact(self.formatter.format(safe_record), self.secrets)


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO)
    secrets = {
        variant
        for name, value in os.environ.items()
        if value and SENSITIVE_NAME.fullmatch(name)
        for variant in (value, quote(value, safe=""), quote_plus(value, safe=""))
    }
    secret_values = tuple(sorted(secrets, key=len, reverse=True))
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            if not isinstance(handler.formatter, RedactingFormatter):
                handler.setFormatter(RedactingFormatter(handler.formatter, secret_values))
