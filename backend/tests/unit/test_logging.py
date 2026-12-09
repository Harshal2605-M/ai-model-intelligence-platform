import json
import logging
import sys

from app.core.logging import JsonFormatter, configure_logging
from app.core.redaction import REDACTED
from app.core.request_context import bind_request_id, unbind_request_id

REQUEST_ID = "6a1f0c2e-8b3d-4f5a-9c7e-0d1b2a3c4e5f"


def _record(message: str, *args: object, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, message, args, None)
    record.__dict__.update(extra)
    return record


def test_formatter_emits_json_with_context_request_id() -> None:
    token = bind_request_id(REQUEST_ID)
    try:
        output = json.loads(JsonFormatter().format(_record("hello %s", "world")))
    finally:
        unbind_request_id(token)

    assert output["message"] == "hello world"
    assert output["level"] == "INFO"
    assert output["logger"] == "app.test"
    assert output["request_id"] == REQUEST_ID
    assert output["timestamp"].endswith("+00:00")


def test_formatter_prefers_explicit_request_id() -> None:
    output = json.loads(JsonFormatter().format(_record("x", request_id=REQUEST_ID)))

    assert output["request_id"] == REQUEST_ID


def test_formatter_request_id_is_null_outside_a_request() -> None:
    output = json.loads(JsonFormatter().format(_record("startup")))

    assert output["request_id"] is None


def test_formatter_redacts_extras_and_message() -> None:
    record = _record(
        "calling provider with api_key=%s",
        "sk-live-abc",
        headers={"Authorization": "Bearer tok-123", "Cookie": "session=xyz"},
        refresh_token="rt-456",
        provider="groq",
    )

    rendered = JsonFormatter().format(record)
    output = json.loads(rendered)

    for secret in ("sk-live-abc", "tok-123", "session=xyz", "rt-456"):
        assert secret not in rendered
    assert output["headers"] == {"Authorization": REDACTED, "Cookie": REDACTED}
    assert output["refresh_token"] == REDACTED
    assert output["provider"] == "groq"


def test_formatter_redacts_exception_text() -> None:
    try:
        raise ValueError("connect failed password=hunter2")
    except ValueError:
        record = logging.LogRecord(
            "app.test", logging.ERROR, __file__, 1, "failed", (), sys.exc_info()
        )

    output = json.loads(JsonFormatter().format(record))

    assert "hunter2" not in output["exception"]
    assert "ValueError" in output["exception"]


def test_configure_logging_is_idempotent() -> None:
    configure_logging(debug=False)
    configure_logging(debug=True)

    root = logging.getLogger()
    app_handlers = [h for h in root.handlers if h.get_name() == "app.json"]
    assert len(app_handlers) == 1
    assert isinstance(app_handlers[0].formatter, JsonFormatter)
    assert root.level == logging.DEBUG
    assert logging.getLogger("uvicorn.access").disabled is True
