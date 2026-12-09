import uuid

import httpx
import pytest

from app.core.request_context import REQUEST_ID_HEADER

pytestmark = pytest.mark.anyio

LIVENESS = "/api/v1/health/live"
VALID = "0b6f5d2a-3c4e-4f1a-8b9c-7d6e5f4a3b2c"


async def test_valid_incoming_request_id_is_preserved(client: httpx.AsyncClient) -> None:
    response = await client.get(LIVENESS, headers={REQUEST_ID_HEADER: VALID})

    assert response.headers[REQUEST_ID_HEADER] == VALID
    assert response.json()["meta"]["request_id"] == VALID


async def test_upper_case_request_id_is_normalized(client: httpx.AsyncClient) -> None:
    response = await client.get(LIVENESS, headers={REQUEST_ID_HEADER: VALID.upper()})

    assert response.headers[REQUEST_ID_HEADER] == VALID


async def test_missing_request_id_is_generated(client: httpx.AsyncClient) -> None:
    response = await client.get(LIVENESS)

    assert uuid.UUID(response.headers[REQUEST_ID_HEADER]).version == 4


@pytest.mark.parametrize(
    "malformed",
    ["abc", "1234", VALID + "x", "{" + VALID + "}", "<script>alert(1)</script>", "a" * 500],
)
async def test_malformed_request_id_is_replaced(client: httpx.AsyncClient, malformed: str) -> None:
    response = await client.get(LIVENESS, headers={REQUEST_ID_HEADER: malformed})

    returned = response.headers[REQUEST_ID_HEADER]
    assert returned != malformed
    assert uuid.UUID(returned).version == 4
    assert response.json()["meta"]["request_id"] == returned


async def test_each_request_gets_a_distinct_id(client: httpx.AsyncClient) -> None:
    ids = {(await client.get(LIVENESS)).headers[REQUEST_ID_HEADER] for _ in range(5)}

    assert len(ids) == 5


@pytest.mark.parametrize(
    ("method", "path", "expected_status"),
    [
        ("GET", LIVENESS, 200),
        ("GET", "/api/v1/does-not-exist", 404),
        ("POST", LIVENESS, 405),
        ("POST", "/api/v1/_test/items", 422),
        ("GET", "/api/v1/_test/conflict", 409),
        ("GET", "/api/v1/_test/boom", 500),
    ],
)
async def test_every_response_carries_request_id(
    client: httpx.AsyncClient, method: str, path: str, expected_status: int
) -> None:
    response = await client.request(method, path, headers={REQUEST_ID_HEADER: VALID})

    assert response.status_code == expected_status
    assert response.headers[REQUEST_ID_HEADER] == VALID
    assert response.json()["meta"]["request_id"] == VALID
