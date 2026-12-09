from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.core.request_context import REQUEST_ID_HEADER

pytestmark = pytest.mark.anyio

LogReader = Callable[[], list[dict[str, Any]]]
VALID = "9d8c7b6a-5f4e-4d3c-8b2a-1f0e9d8c7b6a"


def _request_logs(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [entry for entry in logs if entry["message"] == "request completed"]


async def test_request_log_includes_request_id_and_outcome(
    client: httpx.AsyncClient, captured_logs: LogReader
) -> None:
    response = await client.get("/api/v1/health/live", headers={REQUEST_ID_HEADER: VALID})

    [entry] = _request_logs(captured_logs())
    assert response.headers[REQUEST_ID_HEADER] == VALID
    assert entry["request_id"] == VALID
    assert entry["http_method"] == "GET"
    assert entry["http_path"] == "/api/v1/health/live"
    assert entry["status_code"] == 200
    assert entry["duration_ms"] >= 0


async def test_request_log_omits_query_string_and_credentials(
    client: httpx.AsyncClient, captured_logs: LogReader
) -> None:
    await client.get(
        "/api/v1/health/live?access_token=tok-in-query-123",
        headers={"Authorization": "Bearer header-secret-456", "Cookie": "session=cookie-789"},
    )

    rendered = str(captured_logs())
    for secret in ("tok-in-query-123", "header-secret-456", "cookie-789"):
        assert secret not in rendered
    [entry] = _request_logs(captured_logs())
    assert entry["http_path"] == "/api/v1/health/live"


async def test_unhandled_exception_is_logged_with_request_id_and_redacted(
    client: httpx.AsyncClient, captured_logs: LogReader
) -> None:
    await client.get("/api/v1/_test/boom", headers={REQUEST_ID_HEADER: VALID})

    logs = captured_logs()
    [error] = [entry for entry in logs if entry["message"] == "unhandled exception"]
    assert error["level"] == "ERROR"
    assert error["request_id"] == VALID
    assert error["exception_type"] == "RuntimeError"
    assert "RuntimeError" in error["exception"]
    assert "hunter2" not in str(logs)
    [request_entry] = _request_logs(logs)
    assert request_entry["status_code"] == 500
    assert request_entry["request_id"] == VALID
