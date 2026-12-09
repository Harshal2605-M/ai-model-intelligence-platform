"""Helpers shared by tests: deterministic settings and error-raising test routes."""

from typing import Any

import argon2
import httpx
from fastapi import FastAPI
from pydantic import BaseModel

from app.config import Settings
from app.core.exceptions import AppError, ErrorCode
from app.core.security import PasswordHasher
from app.shared.schemas import ErrorDetail

TEST_SECRET_KEY = "test-only-secret-key-0123456789abcdef0123"
LEAKY_EXCEPTION_MESSAGE = "db connection failed: password=hunter2 at /srv/internal/path.py"

# Default dependencies are deliberately unreachable (nothing listens on port 1), so
# tests never touch a developer's real database and readiness fails for real.
UNREACHABLE_DB_PASSWORD = "unreachable-db-password-123"
UNREACHABLE_DATABASE_URL = (
    f"postgresql+psycopg://test_user:{UNREACHABLE_DB_PASSWORD}@127.0.0.1:1/test_db"
)
UNREACHABLE_REDIS_URL = "redis://127.0.0.1:1/0"


def make_settings(**overrides: Any) -> Settings:
    """Settings independent of the developer's environment and `.env` file."""
    values: dict[str, Any] = {
        "app_name": "Test Platform",
        "app_env": "development",
        "debug": False,
        "api_v1_prefix": "/api/v1",
        "secret_key": TEST_SECRET_KEY,
        "database_url": UNREACHABLE_DATABASE_URL,
        "database_connect_timeout_seconds": 2,
        "database_pool_timeout_seconds": 2,
        "redis_url": UNREACHABLE_REDIS_URL,
        "redis_timeout_seconds": 1,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def cheap_password_hasher() -> PasswordHasher:
    """Still Argon2id, with minimal cost so tests stay fast. Never use outside tests."""
    return PasswordHasher(
        argon2.PasswordHasher(time_cost=1, memory_cost=8, parallelism=1, type=argon2.Type.ID)
    )


def api_client(app: FastAPI) -> httpx.AsyncClient:
    """In-process HTTPX client for the ASGI app.

    The server re-raises unhandled exceptions after sending the 500 response;
    `raise_app_exceptions=False` lets tests assert on what a real client receives.
    """
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


class _ItemIn(BaseModel):
    name: str
    quantity: int


def add_test_routes(app: FastAPI) -> None:
    """Routes that exist only in tests, to exercise error handling."""

    async def boom() -> None:
        raise RuntimeError(LEAKY_EXCEPTION_MESSAGE)

    async def create_item(item: _ItemIn, limit: int = 10) -> dict[str, Any]:
        return {"name": item.name, "limit": limit}

    async def conflict() -> None:
        raise AppError(
            ErrorCode.CONFLICT,
            status_code=409,
            message="The suite version is already approved.",
            details=[ErrorDetail(field="status", message="Already approved.", type="state")],
        )

    app.add_api_route("/api/v1/_test/boom", boom, methods=["GET"])
    app.add_api_route("/api/v1/_test/items", create_item, methods=["POST"])
    app.add_api_route("/api/v1/_test/conflict", conflict, methods=["GET"])
