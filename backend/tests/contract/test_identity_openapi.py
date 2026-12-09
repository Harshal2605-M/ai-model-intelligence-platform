"""Identity routes in the generated OpenAPI document (API_CONTRACTS.md 6, 7.7-7.8)."""

from typing import Any

import pytest
from fastapi import FastAPI

EXPECTED_OPERATIONS = {
    ("post", "/api/v1/auth/register"): ("registerUser", "201"),
    ("post", "/api/v1/auth/verify-email"): ("verifyEmail", "200"),
    ("post", "/api/v1/auth/resend-verification"): ("resendVerification", "200"),
    ("post", "/api/v1/auth/login"): ("login", "200"),
    ("post", "/api/v1/auth/refresh"): ("refreshSession", "200"),
    ("post", "/api/v1/auth/logout"): ("logout", "204"),
    ("get", "/api/v1/auth/me"): ("getCurrentUser", "200"),
    ("get", "/api/v1/platform/roles"): ("listPlatformRoles", "200"),
    ("post", "/api/v1/users/{user_id}/platform-roles"): ("assignPlatformRole", "201"),
    ("delete", "/api/v1/users/{user_id}/platform-roles/{role_id}"): ("revokePlatformRole", "204"),
}
BEARER_PROTECTED = {
    ("post", "/api/v1/auth/logout"),
    ("get", "/api/v1/auth/me"),
    ("get", "/api/v1/platform/roles"),
    ("post", "/api/v1/users/{user_id}/platform-roles"),
    ("delete", "/api/v1/users/{user_id}/platform-roles/{role_id}"),
}


@pytest.fixture
def openapi(app: FastAPI) -> dict[str, Any]:
    return app.openapi()


@pytest.mark.parametrize(("operation", "expected"), EXPECTED_OPERATIONS.items())
def test_identity_operation_is_documented(
    openapi: dict[str, Any], operation: tuple[str, str], expected: tuple[str, str]
) -> None:
    method, path = operation
    operation_id, success_status = expected

    spec = openapi["paths"][path][method]

    assert spec["operationId"] == operation_id
    assert success_status in spec["responses"]


@pytest.mark.parametrize(("method", "path"), sorted(BEARER_PROTECTED))
def test_protected_operations_declare_bearer_security(
    openapi: dict[str, Any], method: str, path: str
) -> None:
    assert openapi["paths"][path][method]["security"] == [{"HTTPBearer": []}]


def test_refresh_token_is_never_part_of_a_documented_schema(openapi: dict[str, Any]) -> None:
    schemas = openapi["components"]["schemas"]

    assert "refresh_token" not in repr(schemas)
    assert set(schemas["TokenResponse"]["properties"]) == {
        "access_token",
        "token_type",
        "expires_in",
    }


def test_password_fields_are_documented_as_write_only_secrets(openapi: dict[str, Any]) -> None:
    password = openapi["components"]["schemas"]["RegisterRequest"]["properties"]["password"]

    assert password["format"] == "password"
    assert password["minLength"] == 12
    assert password["maxLength"] == 128
