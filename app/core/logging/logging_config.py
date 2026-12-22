import logging
from collections.abc import Callable


def configure_logging(
    formatter_factory: Callable[[logging.Formatter | None], logging.Formatter],
) -> None:
    """Configure application and server handlers with the supplied formatter."""
    logging.basicConfig(level=logging.INFO)
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            handler.setFormatter(formatter_factory(handler.formatter))
