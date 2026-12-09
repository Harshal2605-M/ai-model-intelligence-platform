"""Rate limits (T3-D14) with real Redis, fail-closed behaviour, and secret hygiene."""

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.infrastructure.email import InMemoryEmailSender
from app.main import close_app_resources
from app.modules.reporting.models import AuditEvent
from tests.helpers import UNREACHABLE_REDIS_URL, api_client, make_settings
from tests.integration.identity.conftest import build_identity_app
from tests.integration.identity.flows import (
    AUTH,
    PASSWORD,
    login,
    refresh_with,
    register,
    register_verified,
    set_cookie,
    token_from_email,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EMAIL = "ada@example.com"


def _assert_rate_limited(response: httpx.Response, window_seconds: int) -> None:
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "RATE_LIMITED"
    assert 0 < int(response.headers["retry-after"]) <= window_seconds


async def test_login_is_limited_to_10_per_15_minutes_per_email_and_ip(
    client: httpx.AsyncClient,
) -> None:
    body = {"email": EMAIL, "password": "wrong password!"}
    for _ in range(10):
        assert (await client.post(f"{AUTH}/login", json=body)).status_code == 401

    limited = await client.post(f"{AUTH}/login", json=body)
    other_email = await client.post(
        f"{AUTH}/login", json={"email": "other@example.com", "password": "wrong password!"}
    )

    _assert_rate_limited(limited, 15 * 60)
    assert other_email.status_code == 401  # the key includes the email


async def test_login_limit_counts_normalized_email(client: httpx.AsyncClient) -> None:
    for variant in [EMAIL, EMAIL.upper(), f" {EMAIL} "] * 4:
        await client.post(f"{AUTH}/login", json={"email": variant, "password": "wrong password!"})

    _assert_rate_limited(
        await client.post(f"{AUTH}/login", json={"email": EMAIL, "password": "x"}), 15 * 60
    )


async def test_registration_is_limited_to_5_per_hour_per_ip(client: httpx.AsyncClient) -> None:
    for index in range(5):
        assert (await register(client, f"user{index}@example.com")).status_code == 201

    _assert_rate_limited(await register(client, "user5@example.com"), 3600)


async def test_verification_is_limited_to_10_per_hour_per_ip(client: httpx.AsyncClient) -> None:
    for _ in range(10):
        response = await client.post(f"{AUTH}/verify-email", json={"token": "wrong"})
        assert response.status_code == 400

    _assert_rate_limited(await client.post(f"{AUTH}/verify-email", json={"token": "wrong"}), 3600)


async def test_resend_is_limited_to_3_per_hour_per_email_and_ip(client: httpx.AsyncClient) -> None:
    for _ in range(3):
        response = await client.post(f"{AUTH}/resend-verification", json={"email": EMAIL})
        assert response.status_code == 200

    limited = await client.post(f"{AUTH}/resend-verification", json={"email": EMAIL})
    other = await client.post(f"{AUTH}/resend-verification", json={"email": "b@example.com"})

    _assert_rate_limited(limited, 3600)
    assert other.status_code == 200


async def test_refresh_is_limited_to_30_per_15_minutes_per_session_family(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender
) -> None:
    await register_verified(client, outbox, EMAIL)
    session = await login(client, EMAIL)
    other_family = await login(client, EMAIL)
    token = session.refresh_token
    for _ in range(30):
        response = await refresh_with(client, token)
        assert response.status_code == 200
        token = set_cookie(response)[COOKIE_NAME].value

    _assert_rate_limited(await refresh_with(client, token), 15 * 60)
    assert (await refresh_with(client, other_family.refresh_token)).status_code == 200


COOKIE_NAME = "refresh_token"


async def test_rate_limit_keys_do_not_contain_raw_email_or_ip(
    client: httpx.AsyncClient, redis_url: str
) -> None:
    await client.post(f"{AUTH}/login", json={"email": EMAIL, "password": "wrong password!"})

    with Redis.from_url(redis_url) as redis:
        keys = [key.decode() for key in redis.keys("*")]
    assert len(keys) == 1
    assert keys[0].startswith("rl:login:")
    assert EMAIL not in keys[0]
    assert "127.0.0.1" not in keys[0]


async def test_rate_limited_endpoints_fail_closed_when_redis_is_down(
    identity_database_url: str, outbox: InMemoryEmailSender
) -> None:
    settings = make_settings(database_url=identity_database_url, redis_url=UNREACHABLE_REDIS_URL)
    app = build_identity_app(settings, outbox)
    try:
        async with api_client(app) as client:
            login_response = await client.post(
                f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD}
            )
            register_response = await register(client, EMAIL)
    finally:
        close_app_resources(app)

    for response in (login_response, register_response):
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert outbox.sent == []


async def test_passwords_and_tokens_never_reach_logs_or_audit(
    client: httpx.AsyncClient,
    outbox: InMemoryEmailSender,
    db: DbSession,
    captured_logs: Callable[[], list[dict[str, Any]]],
) -> None:
    await register(client, EMAIL)
    verification_token = token_from_email(outbox)
    await client.post(f"{AUTH}/verify-email", json={"token": verification_token})
    session = await login(client, EMAIL)
    rotated = await refresh_with(client, session.refresh_token)
    await refresh_with(client, session.refresh_token)  # reuse, logged as a warning
    new_access = rotated.json()["data"]["access_token"]

    logs = repr(captured_logs())
    audit = repr(
        [
            (event.old_values, event.new_values, event.event_metadata)
            for event in db.scalars(select(AuditEvent))
        ]
    )
    secrets = [
        PASSWORD,
        verification_token,
        session.refresh_token,
        session.access_token,
        new_access,
    ]
    for secret in secrets:
        assert secret not in logs
        assert secret not in audit
    assert "refresh session reuse detected" in logs
