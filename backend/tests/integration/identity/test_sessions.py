"""Login, access tokens, refresh rotation, reuse detection and logout."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession

from app.config import Settings
from app.core.security import hash_opaque_token
from app.infrastructure.email import InMemoryEmailSender
from app.main import close_app_resources
from app.modules.identity.models import RefreshSession, User
from app.modules.reporting.models import AuditEvent
from tests.helpers import api_client, make_settings
from tests.integration.identity.conftest import build_identity_app
from tests.integration.identity.flows import (
    AUTH,
    COOKIE,
    PASSWORD,
    bearer,
    login,
    refresh_with,
    register_verified,
    set_cookie,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EMAIL = "ada@example.com"


@pytest.fixture
async def user_id(client: httpx.AsyncClient, outbox: InMemoryEmailSender) -> str:
    return await register_verified(client, outbox, EMAIL)


# Login ----------------------------------------------------------------------


async def test_login_returns_access_token_and_sets_refresh_cookie(
    client: httpx.AsyncClient, user_id: str
) -> None:
    response = await client.post(
        f"{AUTH}/login", json={"email": "ADA@example.com", "password": PASSWORD}
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 30 * 60
    assert set(data) == {"access_token", "token_type", "expires_in"}
    assert response.headers["cache-control"] == "no-store"

    morsel = set_cookie(response)[COOKIE]
    assert morsel.value
    assert morsel.value not in response.text  # never in the body
    assert morsel["httponly"] is True
    assert morsel["samesite"] == "strict"
    assert morsel["path"] == "/api/v1/auth"
    assert not morsel["secure"]  # development only
    assert 7 * 86400 - 60 <= int(morsel["max-age"]) <= 7 * 86400


async def test_refresh_cookie_is_secure_outside_development(
    identity_database_url: str, redis_url: str, outbox: InMemoryEmailSender
) -> None:
    settings = make_settings(
        app_env="test",
        secret_key="a-real-looking-secret-key-0123456789abcdef",
        database_url=identity_database_url,
        redis_url=redis_url,
    )
    app = build_identity_app(settings, outbox)
    try:
        async with api_client(app) as client:
            await register_verified(client, outbox, EMAIL)
            response = await client.post(
                f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD}
            )
    finally:
        close_app_resources(app)

    assert set_cookie(response)[COOKIE]["secure"] is True


async def test_login_stores_only_the_refresh_token_hash(
    client: httpx.AsyncClient, user_id: str, db: DbSession
) -> None:
    session = await login(client, EMAIL)

    stored = db.scalars(select(RefreshSession)).one()
    assert stored.token_hash == hash_opaque_token(session.refresh_token)
    assert stored.ip_address is None
    assert stored.user_agent is None
    assert db.scalars(select(User)).one().last_login_at is not None


async def test_wrong_password_and_unknown_email_get_the_same_error(
    client: httpx.AsyncClient, user_id: str
) -> None:
    wrong_password = await client.post(
        f"{AUTH}/login", json={"email": EMAIL, "password": "wrong" * 3}
    )
    unknown_email = await client.post(
        f"{AUTH}/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )

    for response in (wrong_password, unknown_email):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"
        assert response.json()["error"]["message"] == "Invalid email or password."
        assert "set-cookie" not in response.headers


async def test_inactive_user_cannot_log_in(
    client: httpx.AsyncClient, user_id: str, db: DbSession
) -> None:
    db.execute(update(User).values(is_active=False))
    db.commit()

    response = await client.post(f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Invalid email or password."


# Access tokens ------------------------------------------------------------------


async def test_me_returns_the_profile(client: httpx.AsyncClient, user_id: str) -> None:
    session = await login(client, EMAIL)

    response = await client.get(f"{AUTH}/me", headers=session.auth_header)

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["id"] == user_id
    assert data["email"] == EMAIL
    assert data["platform_roles"] == ["STANDARD_USER"]
    assert data["email_verified_at"] is not None


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer not-a-jwt"}, {"Authorization": "Basic dXNlcjpwYXNz"}],
)
async def test_me_requires_a_valid_bearer_token(
    client: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    response = await client.get(f"{AUTH}/me", headers=headers)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert response.headers["www-authenticate"] == "Bearer"


async def test_access_token_stops_working_when_user_is_deactivated(
    client: httpx.AsyncClient, user_id: str, db: DbSession
) -> None:
    session = await login(client, EMAIL)
    db.execute(update(User).values(is_active=False))
    db.commit()

    response = await client.get(f"{AUTH}/me", headers=session.auth_header)

    assert response.status_code == 401


# Refresh rotation -----------------------------------------------------------------


async def test_refresh_rotates_the_token_within_the_same_family(
    client: httpx.AsyncClient, user_id: str, db: DbSession
) -> None:
    first = await login(client, EMAIL)

    response = await refresh_with(client, first.refresh_token)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    new_refresh = set_cookie(response)[COOKIE].value
    new_access = response.json()["data"]["access_token"]
    assert new_refresh != first.refresh_token

    old = db.scalars(
        select(RefreshSession).where(
            RefreshSession.token_hash == hash_opaque_token(first.refresh_token)
        )
    ).one()
    new = db.scalars(
        select(RefreshSession).where(RefreshSession.token_hash == hash_opaque_token(new_refresh))
    ).one()
    assert old.revoked_at is not None
    assert old.last_used_at is not None
    assert old.replaced_by_session_id == new.id
    assert new.family_id == old.family_id
    assert new.expires_at == old.expires_at  # rotation never extends the family
    assert new.revoked_at is None

    me_new = await client.get(f"{AUTH}/me", headers=bearer(new_access))
    me_old = await client.get(f"{AUTH}/me", headers=first.auth_header)
    assert me_new.status_code == 200
    assert me_old.status_code == 401  # bound to the rotated session


async def test_refresh_uses_the_cookie_jar(client: httpx.AsyncClient, user_id: str) -> None:
    await login(client, EMAIL)  # the client stores the cookie for /api/v1/auth

    response = await client.post(f"{AUTH}/refresh")

    assert response.status_code == 200


@pytest.mark.parametrize("cookie", [None, "", "unknown-token"])
async def test_refresh_without_a_valid_cookie_is_rejected_and_clears_it(
    client: httpx.AsyncClient, cookie: str | None
) -> None:
    headers = {} if cookie is None else {"Cookie": f"{COOKIE}={cookie}"}

    response = await client.post(f"{AUTH}/refresh", headers=headers)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert int(set_cookie(response)[COOKIE]["max-age"]) == 0


async def test_refresh_after_family_expiry_is_rejected(
    client: httpx.AsyncClient, user_id: str, db: DbSession
) -> None:
    session = await login(client, EMAIL)
    db.execute(update(RefreshSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db.commit()

    refreshed = await refresh_with(client, session.refresh_token)
    me = await client.get(f"{AUTH}/me", headers=session.auth_header)

    assert refreshed.status_code == 401
    assert me.status_code == 401


async def test_refresh_for_deactivated_user_is_rejected(
    client: httpx.AsyncClient, user_id: str, db: DbSession
) -> None:
    session = await login(client, EMAIL)
    db.execute(update(User).values(is_active=False))
    db.commit()

    response = await refresh_with(client, session.refresh_token)

    assert response.status_code == 401


# Reuse detection ------------------------------------------------------------------


async def test_reusing_a_rotated_token_revokes_the_whole_family(
    client: httpx.AsyncClient, user_id: str, db: DbSession
) -> None:
    first = await login(client, EMAIL)
    second = await refresh_with(client, first.refresh_token)
    second_refresh = set_cookie(second)[COOKIE].value
    third = await refresh_with(client, second_refresh)
    latest_refresh = set_cookie(third)[COOKIE].value
    latest_access = third.json()["data"]["access_token"]

    reused = await refresh_with(client, first.refresh_token)  # stolen, already rotated

    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"
    assert int(set_cookie(reused)[COOKIE]["max-age"]) == 0
    sessions = db.scalars(select(RefreshSession)).all()
    assert len(sessions) == 3
    assert all(row.revoked_at is not None for row in sessions)
    # The legitimate holder's newest tokens are dead too.
    assert (await refresh_with(client, latest_refresh)).status_code == 401
    assert (await client.get(f"{AUTH}/me", headers=bearer(latest_access))).status_code == 401

    event = db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "identity.session.refresh_token_reuse_detected"
        )
    ).one()
    assert event.user_id == uuid.UUID(user_id)
    assert event.event_metadata == {
        "family_id": str(sessions[0].family_id),
        "revoked_count": 1,
    }


async def test_reuse_does_not_affect_other_login_sessions(
    client: httpx.AsyncClient, user_id: str
) -> None:
    other_device = await login(client, EMAIL)
    first = await login(client, EMAIL)
    await refresh_with(client, first.refresh_token)

    await refresh_with(client, first.refresh_token)  # reuse: revokes only that family

    assert (await refresh_with(client, other_device.refresh_token)).status_code == 200


# Logout -----------------------------------------------------------------------------


async def test_logout_revokes_session_and_access_token_immediately(
    client: httpx.AsyncClient, user_id: str, db: DbSession
) -> None:
    session = await login(client, EMAIL)

    response = await client.post(f"{AUTH}/logout", headers=session.auth_header)

    assert response.status_code == 204
    assert response.content == b""
    assert int(set_cookie(response)[COOKIE]["max-age"]) == 0
    assert db.scalars(select(RefreshSession)).one().revoked_at is not None
    assert (await client.get(f"{AUTH}/me", headers=session.auth_header)).status_code == 401
    after = await refresh_with(client, session.refresh_token)
    assert after.status_code == 401
    assert after.json()["error"]["code"] == "UNAUTHENTICATED"  # revoked, not reused
    actions = db.scalars(select(AuditEvent.action)).all()
    assert "identity.session.logged_out" in actions
    assert "identity.session.login_succeeded" in actions


async def test_logout_requires_authentication(client: httpx.AsyncClient) -> None:
    response = await client.post(f"{AUTH}/logout")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


# Origin checks ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Origin": "http://localhost:5173", "Sec-Fetch-Site": "cross-site"},
    ],
)
@pytest.mark.parametrize("path", ["/login", "/refresh", "/logout"])
async def test_untrusted_origins_are_refused(
    client: httpx.AsyncClient, user_id: str, path: str, headers: dict[str, str]
) -> None:
    response = await client.post(
        f"{AUTH}{path}", json={"email": EMAIL, "password": PASSWORD}, headers=headers
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize(
    "headers",
    [{}, {"Origin": "http://localhost:5173"}, {"Sec-Fetch-Site": "same-origin"}],
)
async def test_trusted_or_non_browser_login_is_allowed(
    client: httpx.AsyncClient, user_id: str, headers: dict[str, str]
) -> None:
    response = await client.post(
        f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD}, headers=headers
    )

    assert response.status_code == 200


async def test_configured_origin_is_trusted(
    identity_settings: Settings, outbox: InMemoryEmailSender
) -> None:
    settings = identity_settings.model_copy(
        update={"auth_allowed_origins": ("https://app.example.com",)}
    )
    app = build_identity_app(settings, outbox)
    try:
        async with api_client(app) as client:
            await register_verified(client, outbox, EMAIL)
            allowed = await client.post(
                f"{AUTH}/login",
                json={"email": EMAIL, "password": PASSWORD},
                headers={"Origin": "https://app.example.com"},
            )
            default_origin = await client.post(
                f"{AUTH}/login",
                json={"email": EMAIL, "password": PASSWORD},
                headers={"Origin": "http://localhost:5173"},
            )
    finally:
        close_app_resources(app)

    assert allowed.status_code == 200
    assert default_origin.status_code == 403


# Cookie clearing ----------------------------------------------------------------------

COOKIE_SCOPE_ATTRIBUTES = ("path", "samesite", "secure", "httponly", "domain")


@pytest.mark.parametrize(
    "environment",
    [
        {},
        {"app_env": "test", "secret_key": "a-real-looking-secret-key-0123456789abcdef"},
    ],
    ids=["development", "non-development"],
)
async def test_cleared_cookie_matches_the_attributes_it_was_set_with(
    identity_database_url: str,
    redis_url: str,
    outbox: InMemoryEmailSender,
    environment: dict[str, str],
) -> None:
    """A browser only removes a cookie when the clearing Set-Cookie matches its scope."""
    settings = make_settings(database_url=identity_database_url, redis_url=redis_url, **environment)
    app = build_identity_app(settings, outbox)
    try:
        async with api_client(app) as client:
            await register_verified(client, outbox, EMAIL)
            login_response = await client.post(
                f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD}
            )
            access_token = login_response.json()["data"]["access_token"]
            refresh_token = set_cookie(login_response)[COOKIE].value
            logout_response = await client.post(f"{AUTH}/logout", headers=bearer(access_token))
            # The token is now revoked, so this refresh fails and clears the cookie too.
            failed_refresh = await refresh_with(client, refresh_token)
    finally:
        close_app_resources(app)

    created = set_cookie(login_response)[COOKIE]
    assert bool(created["secure"]) is ("app_env" in environment)
    for response in (logout_response, failed_refresh):
        cleared = set_cookie(response)[COOKIE]
        assert cleared.value == ""
        assert int(cleared["max-age"]) == 0
        for attribute in COOKIE_SCOPE_ATTRIBUTES:
            assert cleared[attribute] == created[attribute], attribute
