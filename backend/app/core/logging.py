"""Structured JSON logging with request IDs and secret redaction."""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.redaction import redact_text, redact_value
from app.core.request_context import get_request_id

_HANDLER_NAME = "app.json"

# Attributes present on every LogRecord; anything else was supplied via `extra=`.
# `color_message` is uvicorn's ANSI-coloured duplicate of the message.
_STANDARD_RECORD_ATTRIBUTES = frozenset(
    logging.LogRecord("", logging.INFO, "", 0, "", (), None).__dict__
) | {"message", "asctime", "request_id", "color_message"}


class JsonFormatter(logging.Formatter):
    """Render each record as one JSON object; all text and extras are redacted."""

    def format(self, record: logging.LogRecord) -> str:
        extras = {
            key: value
            for key, value in record.__dict__.items()
            if key not in _STANDARD_RECORD_ATTRIBUTES and not key.startswith("_")
        }
        payload: dict[str, Any] = dict(redact_value(extras))
        payload.update(
            {
                "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "message": redact_text(record.getMessage()),
                "request_id": getattr(record, "request_id", None) or get_request_id(),
            }
        )
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(*, debug: bool) -> None:
    """Install the JSON handler on the root logger. Safe to call repeatedly."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if handler.get_name() == _HANDLER_NAME:
            root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    handler.set_name(_HANDLER_NAME)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(logging.DEBUG if debug else logging.INFO)

    # Route uvicorn's server logs through the JSON handler.
    for name in ("uvicorn", "uvicorn.error"):
        server_logger = logging.getLogger(name)
        server_logger.handlers.clear()
        server_logger.propagate = True

    # uvicorn's access log includes raw query strings, which may carry tokens.
    # RequestContextMiddleware writes a redacted access log entry instead.
    logging.getLogger("uvicorn.access").disabled = True
