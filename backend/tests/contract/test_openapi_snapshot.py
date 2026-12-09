"""The committed OpenAPI snapshot (docs/api/openapi.json) matches the application
and the route catalog in docs/API_CONTRACTS.md.

If a route or schema changes intentionally, regenerate and review the diff:
    python -m app.openapi_export
"""

import copy
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from app.core.openapi import add_common_responses
from app.openapi_export import (
    SNAPSHOT_PATH,
    build_openapi_document,
    render_openapi_document,
)

BACKEND_DIR = Path(__file__).resolve().parents[2]
CONTRACTS_PATH = BACKEND_DIR.parent / "docs" / "API_CONTRACTS.md"

API = "/api/v1"
IMPLEMENTED_OPERATIONS = {
    ("get", f"{API}/health/live"),
    ("get", f"{API}/health/ready"),
    ("post", f"{API}/auth/register"),
    ("post", f"{API}/auth/verify-email"),
    ("post", f"{API}/auth/resend-verification"),
    ("post", f"{API}/auth/login"),
    ("post", f"{API}/auth/refresh"),
    ("post", f"{API}/auth/logout"),
    ("get", f"{API}/auth/me"),
    ("get", f"{API}/platform/roles"),
    ("post", f"{API}/users/{{user_id}}/platform-roles"),
    ("delete", f"{API}/users/{{user_id}}/platform-roles/{{role_id}}"),
}

# A row of the section 6 table: | `METHOD` | `/path` | purpose | permission | `status` |
_CATALOG_ROW = re.compile(r"^\| `(GET|POST|PUT|PATCH|DELETE)` \| `([^`]+)` \|.*\| `(\d{3})` \|$")


@pytest.fixture(scope="module")
def snapshot() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    return document


def _operations(snapshot: dict[str, Any]) -> set[tuple[str, str]]:
    return {
        (method, path) for path, operations in snapshot["paths"].items() for method in operations
    }


def _contract_catalog() -> dict[tuple[str, str], str]:
    """API_CONTRACTS.md section 6 rows: (method, full path) -> success status."""
    catalog: dict[tuple[str, str], str] = {}
    for line in CONTRACTS_PATH.read_text(encoding="utf-8").splitlines():
        match = _CATALOG_ROW.match(line.strip())
        if match:
            method, path, status = match.groups()
            catalog[(method.lower(), f"{API}{path}")] = status
    return catalog


# Drift and determinism ---------------------------------------------------------------


def test_snapshot_matches_the_generated_document() -> None:
    generated = render_openapi_document(build_openapi_document())

    assert SNAPSHOT_PATH.read_text(encoding="utf-8") == generated, (
        "docs/api/openapi.json is out of date. Run `python -m app.openapi_export` "
        "from backend/ and review the diff."
    )


def test_generation_is_independent_of_hash_seed(tmp_path: Path) -> None:
    """Separate interpreters with different hash seeds must produce identical text."""
    script = (
        "import sys\n"
        "from app.openapi_export import build_openapi_document, render_openapi_document\n"
        "with open(sys.argv[1], 'w', encoding='utf-8', newline='') as target:\n"
        "    target.write(render_openapi_document(build_openapi_document()))\n"
    )
    outputs = []
    for seed in ("0", "4242"):
        target = tmp_path / f"openapi-{seed}.json"
        subprocess.run(  # noqa: S603 - fixed interpreter, script and arguments
            [sys.executable, "-c", script, str(target)],
            cwd=BACKEND_DIR,
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            check=True,
            timeout=60,
        )
        outputs.append(target.read_text(encoding="utf-8"))

    assert outputs[0] == outputs[1]
    assert outputs[0] == SNAPSHOT_PATH.read_text(encoding="utf-8")


# Coverage against the contract ------------------------------------------------------------


def test_snapshot_contains_exactly_the_implemented_t1_to_t3_operations(
    snapshot: dict[str, Any],
) -> None:
    assert _operations(snapshot) == IMPLEMENTED_OPERATIONS


def test_every_operation_is_in_the_contract_catalog_with_the_same_status(
    snapshot: dict[str, Any],
) -> None:
    catalog = _contract_catalog()

    assert len(catalog) > 50, "could not parse the API_CONTRACTS.md section 6 table"
    for path, operations in snapshot["paths"].items():
        for method, operation in operations.items():
            assert (method, path) in catalog, f"{method.upper()} {path} is not in section 6"
            success = [status for status in operation["responses"] if status.startswith("2")]
            assert success == [catalog[(method, path)]], (method, path)


# Response documentation ------------------------------------------------------------------------


def _resolve(snapshot: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    """Follow a local `#/components/...` reference."""
    if "$ref" not in item:
        return item
    node: Any = snapshot
    for part in item["$ref"].removeprefix("#/").split("/"):
        node = node[part]
    resolved: dict[str, Any] = node
    return resolved


def test_every_error_response_uses_the_standard_envelope(snapshot: dict[str, Any]) -> None:
    for path, operations in snapshot["paths"].items():
        for method, operation in operations.items():
            for status, response in operation["responses"].items():
                if status.startswith(("4", "5")):
                    resolved = _resolve(snapshot, response)
                    schema = resolved["content"]["application/json"]["schema"]
                    assert schema == {"$ref": "#/components/schemas/ErrorEnvelope"}, (
                        method,
                        path,
                        status,
                    )
    # FastAPI's default 422 body ({"detail": [...]}) is not what the API returns.
    assert "HTTPValidationError" not in snapshot["components"]["schemas"]


def test_refresh_cookie_is_documented(snapshot: dict[str, Any]) -> None:
    auth = f"{API}/auth"
    refresh = snapshot["paths"][f"{auth}/refresh"]["post"]

    assert refresh["parameters"][0]["in"] == "cookie"
    assert refresh["parameters"][0]["name"] == "refresh_token"
    assert "requestBody" not in refresh
    for path in ("login", "refresh"):
        headers = snapshot["paths"][f"{auth}/{path}"]["post"]["responses"]["200"]["headers"]
        cookie = headers["Set-Cookie"]["description"]
        assert "HttpOnly; SameSite=Strict; Path=/api/v1/auth" in cookie
        assert "Cache-Control" in headers
    for path, status in (("refresh", "401"), ("logout", "204")):
        headers = snapshot["paths"][f"{auth}/{path}"]["post"]["responses"][status]["headers"]
        assert "Max-Age=0" in headers["Set-Cookie"]["description"]
    # The refresh token never appears in a response body schema.
    assert "refresh_token" not in json.dumps(snapshot["components"]["schemas"])


def test_bearer_scheme_and_error_headers_are_documented(snapshot: dict[str, Any]) -> None:
    assert snapshot["components"]["securitySchemes"]["HTTPBearer"] == {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
        "description": "Access token from /auth/login.",
    }
    for operations in snapshot["paths"].values():
        for operation in operations.values():
            responses = operation["responses"]
            if "429" in responses:
                assert "Retry-After" in responses["429"]["headers"]
            if operation.get("security") and "401" in responses:
                assert "WWW-Authenticate" in responses["401"]["headers"]


def test_every_operation_documents_internal_error(snapshot: dict[str, Any]) -> None:
    internal_error = snapshot["components"]["responses"]["InternalError"]

    assert internal_error["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ErrorEnvelope"
    }
    for operations in snapshot["paths"].values():
        for operation in operations.values():
            assert operation["responses"]["500"] == {"$ref": "#/components/responses/InternalError"}


def test_every_response_documents_the_request_id_header(snapshot: dict[str, Any]) -> None:
    header = snapshot["components"]["headers"]["X-Request-ID"]

    assert header["required"] is True
    assert header["schema"] == {"type": "string", "format": "uuid"}
    count = 0
    for operations in snapshot["paths"].values():
        for operation in operations.values():
            for response in operation["responses"].values():
                headers = _resolve(snapshot, response)["headers"]
                assert headers["X-Request-ID"] == {"$ref": "#/components/headers/X-Request-ID"}
                count += 1
    assert count > len(IMPLEMENTED_OPERATIONS)


def test_common_additions_are_idempotent() -> None:
    document = build_openapi_document()

    assert add_common_responses(copy.deepcopy(document)) == document
