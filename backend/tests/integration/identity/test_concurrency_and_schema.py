"""Row-locking behaviour under concurrent requests, and identity schema constraints."""

import asyncio

import httpx
import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.infrastructure.email import InMemoryEmailSender
from app.modules.identity.models import PlatformRole, RefreshSession
from tests.integration.identity.flows import (
    ADMIN_EMAIL,
    API,
    login,
    register_verified,
    role_id,
    run_bootstrap,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_concurrent_refresh_with_one_token_is_treated_as_reuse(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender, db: DbSession
) -> None:
    await register_verified(client, outbox, "ada@example.com")
    session = await login(client, "ada@example.com")
    client.cookies.clear()
    headers = {"Cookie": f"refresh_token={session.refresh_token}"}

    first, second = await asyncio.gather(
        client.post(f"{API}/auth/refresh", headers=headers),
        client.post(f"{API}/auth/refresh", headers=headers),
    )

    # Strict reuse detection (T3-D6): exactly one rotation wins, the other is reuse.
    assert sorted([first.status_code, second.status_code]) == [200, 401]
    loser = first if first.status_code == 401 else second
    assert loser.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"
    assert all(row.revoked_at is not None for row in db.scalars(select(RefreshSession)))


async def test_two_admins_revoking_each_other_cannot_leave_no_admin(
    client: httpx.AsyncClient,
    outbox: InMemoryEmailSender,
    identity_engine: Engine,
    db: DbSession,
) -> None:
    run_bootstrap(identity_engine)
    first = await login(client, ADMIN_EMAIL)
    second_id = await register_verified(client, outbox, "second@example.com")
    admin_role = role_id(db, "PLATFORM_ADMIN")
    await client.post(
        f"{API}/users/{second_id}/platform-roles",
        json={"role_id": str(admin_role)},
        headers=first.auth_header,
    )
    second = await login(client, "second@example.com")
    first_id = (await client.get(f"{API}/auth/me", headers=first.auth_header)).json()["data"]["id"]

    results = await asyncio.gather(
        client.delete(
            f"{API}/users/{second_id}/platform-roles/{admin_role}", headers=first.auth_header
        ),
        client.delete(
            f"{API}/users/{first_id}/platform-roles/{admin_role}", headers=second.auth_header
        ),
    )

    statuses = sorted(response.status_code for response in results)
    # One revocation wins. The other is refused: either as the last admin (409) or
    # because its caller just lost the admin role (403).
    assert statuses[0] == 204
    assert statuses[1] in {403, 409}
    remaining = db.execute(
        text("SELECT count(*) FROM user_platform_roles WHERE role_id = :role"),
        {"role": admin_role},
    ).scalar_one()
    assert remaining == 1


def test_platform_roles_are_seeded(db: DbSession) -> None:
    roles = db.scalars(select(PlatformRole).order_by(PlatformRole.name)).all()

    assert [role.name for role in roles] == ["PLATFORM_ADMIN", "STANDARD_USER"]


@pytest.mark.parametrize("email", ["Ada@example.com", " ada@example.com", "ada@example.com "])
def test_database_rejects_non_normalized_email(identity_engine: Engine, email: str) -> None:
    with (
        pytest.raises(IntegrityError, match="ck_users_email_normalized"),
        identity_engine.begin() as connection,
    ):
        connection.execute(
            text("INSERT INTO users (email, password_hash, full_name) VALUES (:email, 'x', 'Ada')"),
            {"email": email},
        )
