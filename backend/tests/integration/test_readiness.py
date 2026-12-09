"""Readiness against real PostgreSQL and Redis containers."""

import httpx
import pytest

from app.config import Settings
from app.main import close_app_resources, create_app
from tests.helpers import UNREACHABLE_REDIS_URL, api_client, make_settings

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

READY = "/api/v1/health/ready"


async def _get_ready(settings: Settings) -> httpx.Response:
    app = create_app(settings)
    try:
        async with api_client(app) as client:
            return await client.get(READY)
    finally:
        close_app_resources(app)


async def test_ready_with_real_postgres_and_redis(integration_settings: Settings) -> None:
    response = await _get_ready(integration_settings)

    assert response.status_code == 200
    assert response.json()["data"] == {
        "status": "ready",
        "checks": {"database": "ok", "redis": "ok"},
    }


async def test_not_ready_when_redis_is_down_but_postgres_is_up(postgres_url: str) -> None:
    settings = make_settings(database_url=postgres_url, redis_url=UNREACHABLE_REDIS_URL)

    response = await _get_ready(settings)

    assert response.status_code == 503
    details = response.json()["error"]["details"]
    assert [detail["field"] for detail in details] == ["redis"]
