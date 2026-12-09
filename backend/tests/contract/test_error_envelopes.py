from typing import Any

import httpx
import pytest

from app.core.request_context import REQUEST_ID_HEADER
from app.main import close_app_resources, create_app
from tests.helpers import LEAKY_EXCEPTION_MESSAGE, add_test_routes, api_client, make_settings

pytestmark = pytest.mark.anyio

ITEMS = "/api/v1/_test/items"


def _assert_error_envelope(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/json")
    body: dict[str, Any] = response.json()
    assert set(body) == {"success", "error", "meta"}
    assert body["success"] is False
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str)
    assert body["error"]["message"]
    assert isinstance(body["error"]["details"], list)
    assert body["meta"] == {"request_id": response.headers[REQUEST_ID_HEADER]}
    return body


async def test_unknown_route_returns_resource_not_found(client: httpx.AsyncClient) -> None:
    body = _assert_error_envelope(await client.get("/api/v1/nope"), 404, "RESOURCE_NOT_FOUND")

    assert body["error"]["message"] == "The requested resource was not found."
    assert body["error"]["details"] == []


async def test_wrong_method_returns_enveloped_405_with_allow_header(
    client: httpx.AsyncClient,
) -> None:
    response = await client.delete("/api/v1/health/live")

    _assert_error_envelope(response, 405, "METHOD_NOT_ALLOWED")
    assert "GET" in response.headers["allow"]


async def test_validation_error_lists_field_details(client: httpx.AsyncClient) -> None:
    response = await client.post(f"{ITEMS}?limit=many", json={"quantity": "three"})

    body = _assert_error_envelope(response, 422, "VALIDATION_ERROR")
    by_field = {detail["field"]: detail for detail in body["error"]["details"]}
    assert set(by_field) == {"query.limit", "body.name", "body.quantity"}
    assert by_field["body.name"]["type"] == "missing"
    assert by_field["query.limit"]["type"] == "int_parsing"
    for detail in by_field.values():
        assert set(detail) == {"field", "message", "type"}
        assert detail["message"]


async def test_validation_error_does_not_echo_rejected_input(client: httpx.AsyncClient) -> None:
    response = await client.post(ITEMS, json={"name": "x", "quantity": "password-hunter2"})

    _assert_error_envelope(response, 422, "VALIDATION_ERROR")
    assert "hunter2" not in response.text


async def test_malformed_json_is_a_validation_error(client: httpx.AsyncClient) -> None:
    response = await client.post(
        ITEMS, content=b'{"name": ', headers={"content-type": "application/json"}
    )

    body = _assert_error_envelope(response, 422, "VALIDATION_ERROR")
    assert body["error"]["details"][0]["type"] == "json_invalid"


async def test_valid_request_still_succeeds(client: httpx.AsyncClient) -> None:
    response = await client.post(f"{ITEMS}?limit=3", json={"name": "a", "quantity": 1})

    assert response.status_code == 200


async def test_unhandled_exception_returns_generic_500(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/_test/boom")

    body = _assert_error_envelope(response, 500, "INTERNAL_ERROR")
    assert body["error"] == {
        "code": "INTERNAL_ERROR",
        "message": "An unexpected internal error occurred.",
        "details": [],
    }
    for leaked in (
        "hunter2",
        "RuntimeError",
        "Traceback",
        "/srv/internal",
        LEAKY_EXCEPTION_MESSAGE,
    ):
        assert leaked not in response.text


async def test_debug_setting_does_not_expose_tracebacks() -> None:
    app = create_app(make_settings(debug=True))
    add_test_routes(app)
    try:
        async with api_client(app) as client:
            response = await client.get("/api/v1/_test/boom")
    finally:
        close_app_resources(app)

    _assert_error_envelope(response, 500, "INTERNAL_ERROR")
    assert "Traceback" not in response.text
    assert "hunter2" not in response.text


async def test_app_error_renders_its_code_message_and_details(client: httpx.AsyncClient) -> None:
    body = _assert_error_envelope(await client.get("/api/v1/_test/conflict"), 409, "CONFLICT")

    assert body["error"]["message"] == "The suite version is already approved."
    assert body["error"]["details"] == [
        {"field": "status", "message": "Already approved.", "type": "state"}
    ]
