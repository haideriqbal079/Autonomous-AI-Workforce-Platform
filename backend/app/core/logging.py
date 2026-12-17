"""Structured JSON logging with per-request correlation IDs.

JSON logs in every environment so log aggregation needs no format switching.
``correlation_id`` (default: request ID middleware) is attached to every record.
"""

import contextvars
import json
import logging
import re
import sys
from typing import Any

from app.core.config import get_settings

correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "correlation_id", default="-"
)

# Values that must never appear in logs even if logged by mistake.
_REDACTED_KEYS = {
    "password",
    "token",
    "api_key",
    "secret",
    "authorization",
    "groq_api_key",
    "openrouter_api_key",
    "openai_api_key",
}


class QueryTokenRedactionFilter(logging.Filter):
    """Remove websocket bearer tokens embedded in Uvicorn request targets."""

    _TOKEN_QUERY = re.compile(r"([?&]token=)[^&\s\"']+", re.IGNORECASE)

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = self._TOKEN_QUERY.sub(r"\1[REDACTED]", message)
        if redacted != message:
            # getMessage() has already applied %-formatting, so clear args to
            # prevent the original URL from being formatted again downstream.
            record.msg = redacted
            record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": correlation_id_var.get(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(
                {k: ("[REDACTED]" if k.lower() in _REDACTED_KEYS else v) for k, v in extra.items()}
            )
        return json.dumps(payload, default=str)


def setup_logging() -> None:
    settings = get_settings()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.log_level.upper())
    # Uvicorn configures its own loggers; align them with ours.
    for name in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers = [handler]
        logger.propagate = False
        if not any(isinstance(item, QueryTokenRedactionFilter) for item in logger.filters):
            logger.addFilter(QueryTokenRedactionFilter())


def log_extra(**fields: Any) -> dict[str, dict[str, Any]]:
    """Structured fields: ``logger.info("msg", extra=log_extra(workflow_id=x))``."""
    return {"extra_fields": fields}
