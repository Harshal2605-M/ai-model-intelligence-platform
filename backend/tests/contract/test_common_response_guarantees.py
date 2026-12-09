"""Runtime evidence for the shared guarantees documented in the OpenAPI snapshot.

Every implemented operation is called with a request that fails (or succeeds)
before touching PostgreSQL or Redis, and the real response must carry
`X-Request-ID` equal to `meta.request_id`. An unexpected exception inside an
identity operation must produce the documented 500 `INTERNAL_ERROR` envelope.
"""

import uuid

import httpx
import pytest
from fastapi import FastAPI

from app.modules.identity.dependencies import get_auth_service

pytestmark = pytest.mark.anyio

SOME_ID = str(uuid.uuid4())
# (method, path, json body): each needs no database or Redis to answer.
REQUESTS = [
    ("GET", "/api/v1/health/live", None),  # 200
    ("GET", "/api/v1/health/ready", None),  # 503: dependencies unreachable in tests
    ("POST", "/api/v1/auth/register", {}),  # 422
    ("POST", "/api/v1/auth/verify-email", {}),  # 422
    ("POST", "/api/v1/auth/resend-verification", {}),  # 422
    ("POST", "/api/v1/auth/login", {}),  # 422
    ("POST", "/api/v1/auth/refresh", None),  # 401: no cookie
    ("POST", "/api/v1/auth/logout", None),  # 401: no token
    ("GET", "/api/v1/auth/me", None),  # 401
    ("GET", "/api/v1/platform/roles", None),  # 401
    ("POST", f"/api/v1/users/{SOME_ID}/platform-roles", {"role_id": SOME_ID}),  # 401
    ("DELETE", f"/api/v1/users/{SOME_ID}/platform-roles/{SOME_ID}", None),  # 401
]


@pytest.mark.parametrize(("method", "path", "body"), REQUESTS)
async def test_every_operation_returns_the_request_id_header(
    client: httpx.AsyncClient, method: str, path: str, body: dict[str, str] | None
) -> None:
    response = await client.request(method, path, json=body)

    request_id = response.headers["x-request-id"]
    assert str(uuid.UUID(request_id)) == request_id
    assert response.json()["meta"]["request_id"] == request_id


async def test_unexpected_error_in_an_identity_operation_is_a_500_envelope(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    def broken_service() -> None:
        raise RuntimeError("unexpected failure with secret=hunter2")

    app.dependency_overrides[get_auth_service] = broken_service

    response = await client.post(
        "/api/v1/auth/login", json={"email": "ada@example.com", "password": "x"}
    )

    assert response.status_code == 500
    body = response.json()
    assert body["error"] == {
        "code": "INTERNAL_ERROR",
        "message": "An unexpected internal error occurred.",
        "details": [],
    }
    assert body["meta"]["request_id"] == response.headers["x-request-id"]
    assert "hunter2" not in response.text
