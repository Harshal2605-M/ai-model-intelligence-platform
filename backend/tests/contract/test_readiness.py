"""Readiness contract. Default test settings point at unreachable PostgreSQL and
Redis, so the failure cases exercise real connection failures (no mocks)."""

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.core import health
from app.core.request_context import REQUEST_ID_HEADER
from tests.helpers import UNREACHABLE_DB_PASSWORD

pytestmark = pytest.mark.anyio

READY = "/api/v1/health/ready"
VALID_ID = "5e1a2b3c-4d5e-4f60-8a1b-2c3d4e5f6a7b"
LogReader = Callable[[], list[dict[str, Any]]]


def _dependency_details(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {detail["field"]: detail for detail in body["error"]["details"]}


async def test_unavailable_dependencies_return_503_envelope(client: httpx.AsyncClient) -> None:
    response = await client.get(READY, headers={REQUEST_ID_HEADER: VALID_ID})

    assert response.status_code == 503
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert body["error"]["message"] == "A required dependency is unavailable."
    assert _dependency_details(body) == {
        "database": {
            "field": "database",
            "message": "Dependency is unavailable.",
            "type": "dependency_unavailable",
        },
        "redis": {
            "field": "redis",
            "message": "Dependency is unavailable.",
            "type": "dependency_unavailable",
        },
    }
    assert body["meta"]["request_id"] == VALID_ID
    assert response.headers[REQUEST_ID_HEADER] == VALID_ID


async def test_503_never_exposes_connection_details(
    client: httpx.AsyncClient, captured_logs: LogReader
) -> None:
    response = await client.get(READY)

    for leaked in (
        UNREACHABLE_DB_PASSWORD,
        "test_user",
        "127.0.0.1",
        "postgresql",
        "redis://",
        "OperationalError",
        "ConnectionError",
        "Traceback",
    ):
        assert leaked not in response.text
    assert UNREACHABLE_DB_PASSWORD not in str(captured_logs())


async def test_dependency_failures_are_logged_with_request_id(
    client: httpx.AsyncClient, captured_logs: LogReader
) -> None:
    await client.get(READY, headers={REQUEST_ID_HEADER: VALID_ID})

    failures = {entry["dependency"]: entry for entry in captured_logs() if "dependency" in entry}
    assert set(failures) == {"database", "redis"}
    for entry in failures.values():
        assert entry["level"] == "WARNING"
        assert entry["request_id"] == VALID_ID
        assert entry["exception_type"]


@pytest.mark.parametrize(
    ("database_ok", "redis_ok", "expected_unavailable"),
    [(True, False, {"redis"}), (False, True, {"database"})],
)
async def test_each_dependency_is_reported_independently(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    database_ok: bool,
    redis_ok: bool,
    expected_unavailable: set[str],
) -> None:
    monkeypatch.setattr(health, "database_is_available", lambda _engine: database_ok)
    monkeypatch.setattr(health, "redis_is_available", lambda _client: redis_ok)

    response = await client.get(READY)

    assert response.status_code == 503
    assert set(_dependency_details(response.json())) == expected_unavailable


async def test_ready_when_all_dependencies_are_available(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(health, "database_is_available", lambda _engine: True)
    monkeypatch.setattr(health, "redis_is_available", lambda _client: True)

    response = await client.get(READY, headers={REQUEST_ID_HEADER: VALID_ID})

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "data": {"status": "ready", "checks": {"database": "ok", "redis": "ok"}},
        "meta": {"request_id": VALID_ID},
    }
    assert response.headers[REQUEST_ID_HEADER] == VALID_ID


async def test_liveness_is_independent_of_dependencies(client: httpx.AsyncClient) -> None:
    assert (await client.get(READY)).status_code == 503

    assert (await client.get("/api/v1/health/live")).status_code == 200


async def test_openapi_documents_readiness_responses(app: FastAPI) -> None:
    operation = app.openapi()["paths"][READY]["get"]

    assert operation["operationId"] == "getReadiness"
    assert set(operation["responses"]) >= {"200", "503"}
    error_ref = operation["responses"]["503"]["content"]["application/json"]["schema"]["$ref"]
    assert error_ref.endswith("/ErrorEnvelope")
