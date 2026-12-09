"""Centralized OpenAPI additions for behaviour shared by every operation.

Two guarantees come from application-wide machinery rather than from any route,
so they are documented here once instead of on each route:

- `X-Request-ID` is set on every response by `RequestContextMiddleware`, and on
  500 responses by `error_response` (API_CONTRACTS.md section 1).
- Any operation can fail unexpectedly; the catch-all exception handler then
  returns `500 INTERNAL_ERROR` in the standard `ErrorEnvelope` (section 3.1).

Both are defined as reusable components and referenced from every operation.
This only changes the generated document, not request handling.
"""

from typing import Any

from fastapi import FastAPI

REQUEST_ID_HEADER_REF = {"$ref": "#/components/headers/X-Request-ID"}
INTERNAL_ERROR_RESPONSE_REF = {"$ref": "#/components/responses/InternalError"}
_ERROR_ENVELOPE_REF = {"$ref": "#/components/schemas/ErrorEnvelope"}
_HTTP_METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})

_REQUEST_ID_HEADER: dict[str, Any] = {
    "description": (
        "Request ID, equal to `meta.request_id` in the body. A client-supplied "
        "canonical UUID is echoed in lower case; otherwise the server generates one."
    ),
    "required": True,
    "schema": {"type": "string", "format": "uuid"},
}

_INTERNAL_ERROR_RESPONSE: dict[str, Any] = {
    "description": (
        "`INTERNAL_ERROR`: an unexpected server error. The body never contains "
        "exception details; they are logged server-side with the request ID."
    ),
    "headers": {"X-Request-ID": REQUEST_ID_HEADER_REF},
    "content": {"application/json": {"schema": _ERROR_ENVELOPE_REF}},
}


def add_common_responses(schema: dict[str, Any]) -> dict[str, Any]:
    """Add the shared header and 500 response to `schema` in place. Idempotent."""
    components = schema.setdefault("components", {})
    if "ErrorEnvelope" not in components.get("schemas", {}):
        raise RuntimeError("ErrorEnvelope schema is missing from the OpenAPI components")
    components.setdefault("headers", {})["X-Request-ID"] = _REQUEST_ID_HEADER
    components.setdefault("responses", {})["InternalError"] = _INTERNAL_ERROR_RESPONSE

    for path_item in schema.get("paths", {}).values():
        for method, operation in path_item.items():
            if method not in _HTTP_METHODS:
                continue
            responses: dict[str, Any] = operation["responses"]
            responses.setdefault("500", INTERNAL_ERROR_RESPONSE_REF)
            for response in responses.values():
                if "$ref" in response:  # the shared component already declares the header
                    continue
                response.setdefault("headers", {})["X-Request-ID"] = REQUEST_ID_HEADER_REF
    return schema


def install_openapi_customization(app: FastAPI) -> None:
    """Wrap `app.openapi` so the cached document includes the common additions."""
    generate = app.openapi

    def openapi() -> dict[str, Any]:
        return add_common_responses(generate())

    app.openapi = openapi  # type: ignore[method-assign]
