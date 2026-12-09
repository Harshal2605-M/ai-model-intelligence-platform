import uuid

import httpx
import pytest
from fastapi import FastAPI

from app.core.request_context import REQUEST_ID_HEADER

pytestmark = pytest.mark.anyio

LIVENESS = "/api/v1/health/live"


async def test_liveness_returns_success_envelope(client: httpx.AsyncClient) -> None:
    response = await client.get(LIVENESS)

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "success": True,
        "data": {"status": "ok"},
        "meta": {"request_id": response.headers[REQUEST_ID_HEADER]},
    }
    uuid.UUID(body["meta"]["request_id"])


async def test_routes_are_mounted_under_api_v1(client: httpx.AsyncClient) -> None:
    assert (await client.get("/health/live")).status_code == 404


async def test_openapi_documents_liveness_with_envelope(app: FastAPI) -> None:
    spec = app.openapi()

    assert spec["openapi"].startswith("3.1")
    operation = spec["paths"][LIVENESS]["get"]
    assert operation["operationId"] == "getLiveness"
    schema_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert "SuccessEnvelope" in schema_ref
