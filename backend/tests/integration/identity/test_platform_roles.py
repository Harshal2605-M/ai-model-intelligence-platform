"""Platform-role endpoints (API_CONTRACTS.md 7.8) and the admin bootstrap CLI."""

import uuid

import httpx
import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session as DbSession

from app.infrastructure.email import InMemoryEmailSender
from app.modules.identity import cli
from app.modules.identity.models import User
from app.modules.reporting.models import AuditEvent
from tests.integration.identity.flows import (
    ADMIN_EMAIL,
    API,
    PASSWORD,
    Session,
    login,
    register_verified,
    role_id,
    run_bootstrap,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
async def admin(client: httpx.AsyncClient, identity_engine: Engine) -> Session:
    code, _, stderr = run_bootstrap(identity_engine)
    assert code == 0, stderr
    return await login(client, ADMIN_EMAIL)


@pytest.fixture
async def member(client: httpx.AsyncClient, outbox: InMemoryEmailSender) -> tuple[str, Session]:
    user_id = await register_verified(client, outbox, "member@example.com")
    return user_id, await login(client, "member@example.com")


# Bootstrap CLI ------------------------------------------------------------------


async def test_bootstrap_creates_a_verified_admin(identity_engine: Engine, db: DbSession) -> None:
    code, stdout, _ = run_bootstrap(identity_engine, email=" Admin@Example.com ")

    assert code == 0
    assert "Platform administrator created" in stdout
    assert PASSWORD not in stdout
    user = db.scalars(select(User)).one()
    assert user.email == ADMIN_EMAIL
    assert user.email_verified_at is not None
    assert user.password_hash.startswith("$argon2id$")
    event = db.scalars(select(AuditEvent)).one()
    assert event.action == "identity.platform_admin.bootstrapped"
    assert event.user_id is None  # system action
    assert event.resource_id == user.id


async def test_bootstrapped_admin_can_log_in_and_has_both_roles(
    client: httpx.AsyncClient, admin: Session
) -> None:
    response = await client.get(f"{API}/auth/me", headers=admin.auth_header)

    assert response.json()["data"]["platform_roles"] == ["PLATFORM_ADMIN", "STANDARD_USER"]


async def test_bootstrap_refuses_when_an_admin_exists(
    identity_engine: Engine, db: DbSession
) -> None:
    run_bootstrap(identity_engine)

    code, _, stderr = run_bootstrap(identity_engine, email="second@example.com")

    assert code == 1
    assert "already exists" in stderr
    assert len(db.scalars(select(User)).all()) == 1


async def test_bootstrap_refuses_an_existing_email(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender, identity_engine: Engine
) -> None:
    await register_verified(client, outbox, ADMIN_EMAIL)

    code, _, stderr = run_bootstrap(identity_engine)

    assert code == 1
    assert "email already exists" in stderr


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"password": "short"}, "Password must be"),
        ({"email": "not-an-email"}, "Invalid email address"),
        ({"full_name": "   "}, "Invalid full name"),
        ({"prompt_answers": [PASSWORD, PASSWORD + "x"]}, "Passwords do not match"),
    ],
)
async def test_bootstrap_rejects_invalid_input(
    identity_engine: Engine, db: DbSession, kwargs: dict[str, object], message: str
) -> None:
    code, _, stderr = run_bootstrap(identity_engine, **kwargs)  # type: ignore[arg-type]

    assert code == 2
    assert message in stderr
    assert db.scalars(select(User)).all() == []


async def test_bootstrap_accepts_a_matching_interactive_password(identity_engine: Engine) -> None:
    code, _, _ = run_bootstrap(identity_engine, prompt_answers=[PASSWORD, PASSWORD])

    assert code == 0


def test_cli_has_no_password_argument() -> None:
    with pytest.raises(SystemExit):
        cli.main(["bootstrap-admin", "--email", "a@b.co", "--full-name", "A", "--password", "x"])


# Access control -----------------------------------------------------------------


async def test_role_endpoints_require_authentication(client: httpx.AsyncClient) -> None:
    some_id = uuid.uuid4()
    responses = [
        await client.get(f"{API}/platform/roles"),
        await client.post(f"{API}/users/{some_id}/platform-roles", json={"role_id": str(some_id)}),
        await client.delete(f"{API}/users/{some_id}/platform-roles/{some_id}"),
    ]

    for response in responses:
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


async def test_role_endpoints_forbid_standard_users(
    client: httpx.AsyncClient, member: tuple[str, Session], db: DbSession
) -> None:
    user_id, session = member
    admin_role = role_id(db, "PLATFORM_ADMIN")
    responses = [
        await client.get(f"{API}/platform/roles", headers=session.auth_header),
        await client.post(
            f"{API}/users/{user_id}/platform-roles",
            json={"role_id": str(admin_role)},
            headers=session.auth_header,
        ),
        await client.delete(
            f"{API}/users/{user_id}/platform-roles/{role_id(db, 'STANDARD_USER')}",
            headers=session.auth_header,
        ),
    ]

    for response in responses:
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"
    me = await client.get(f"{API}/auth/me", headers=session.auth_header)
    assert me.json()["data"]["platform_roles"] == ["STANDARD_USER"]


# Admin operations ---------------------------------------------------------------


async def test_admin_lists_seeded_roles(client: httpx.AsyncClient, admin: Session) -> None:
    response = await client.get(f"{API}/platform/roles", headers=admin.auth_header)

    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert [item["name"] for item in items] == ["PLATFORM_ADMIN", "STANDARD_USER"]
    assert all(item["description"] for item in items)


async def test_admin_assigns_a_role_which_takes_effect_immediately(
    client: httpx.AsyncClient, admin: Session, member: tuple[str, Session], db: DbSession
) -> None:
    user_id, member_session = member
    admin_role = role_id(db, "PLATFORM_ADMIN")

    response = await client.post(
        f"{API}/users/{user_id}/platform-roles",
        json={"role_id": str(admin_role)},
        headers=admin.auth_header,
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["user_id"] == user_id
    assert data["role"]["name"] == "PLATFORM_ADMIN"
    assert data["assigned_by"] is not None
    # The member's existing access token now passes the admin check.
    roles = await client.get(f"{API}/platform/roles", headers=member_session.auth_header)
    assert roles.status_code == 200
    event = db.scalars(
        select(AuditEvent).where(AuditEvent.action == "identity.platform_role.assigned")
    ).one()
    assert event.resource_id == uuid.UUID(user_id)
    assert event.new_values == {"role": "PLATFORM_ADMIN"}


async def test_assigning_an_existing_role_conflicts(
    client: httpx.AsyncClient, admin: Session, member: tuple[str, Session], db: DbSession
) -> None:
    user_id, _ = member

    response = await client.post(
        f"{API}/users/{user_id}/platform-roles",
        json={"role_id": str(role_id(db, "STANDARD_USER"))},
        headers=admin.auth_header,
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT"


async def test_assigning_to_unknown_user_or_role_is_404(
    client: httpx.AsyncClient, admin: Session, member: tuple[str, Session], db: DbSession
) -> None:
    user_id, _ = member
    unknown_user = await client.post(
        f"{API}/users/{uuid.uuid4()}/platform-roles",
        json={"role_id": str(role_id(db, "PLATFORM_ADMIN"))},
        headers=admin.auth_header,
    )
    unknown_role = await client.post(
        f"{API}/users/{user_id}/platform-roles",
        json={"role_id": str(uuid.uuid4())},
        headers=admin.auth_header,
    )

    for response in (unknown_user, unknown_role):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


async def test_admin_revokes_a_role_which_takes_effect_immediately(
    client: httpx.AsyncClient, admin: Session, member: tuple[str, Session], db: DbSession
) -> None:
    user_id, member_session = member
    admin_role = role_id(db, "PLATFORM_ADMIN")
    await client.post(
        f"{API}/users/{user_id}/platform-roles",
        json={"role_id": str(admin_role)},
        headers=admin.auth_header,
    )

    response = await client.delete(
        f"{API}/users/{user_id}/platform-roles/{admin_role}", headers=admin.auth_header
    )

    assert response.status_code == 204
    roles = await client.get(f"{API}/platform/roles", headers=member_session.auth_header)
    assert roles.status_code == 403
    event = db.scalars(
        select(AuditEvent).where(AuditEvent.action == "identity.platform_role.revoked")
    ).one()
    assert event.old_values == {"role": "PLATFORM_ADMIN"}


async def test_revoking_an_unassigned_role_is_404(
    client: httpx.AsyncClient, admin: Session, member: tuple[str, Session], db: DbSession
) -> None:
    user_id, _ = member

    response = await client.delete(
        f"{API}/users/{user_id}/platform-roles/{role_id(db, 'PLATFORM_ADMIN')}",
        headers=admin.auth_header,
    )

    assert response.status_code == 404


async def test_the_last_platform_admin_cannot_be_removed(
    client: httpx.AsyncClient, admin: Session, db: DbSession
) -> None:
    me = await client.get(f"{API}/auth/me", headers=admin.auth_header)
    admin_id = me.json()["data"]["id"]

    response = await client.delete(
        f"{API}/users/{admin_id}/platform-roles/{role_id(db, 'PLATFORM_ADMIN')}",
        headers=admin.auth_header,
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT"
    assert (await client.get(f"{API}/platform/roles", headers=admin.auth_header)).status_code == 200


@pytest.mark.parametrize(
    "path",
    ["/users/not-a-uuid/platform-roles"],
)
async def test_invalid_ids_are_validation_errors(
    client: httpx.AsyncClient, admin: Session, path: str
) -> None:
    response = await client.post(
        f"{API}{path}", json={"role_id": str(uuid.uuid4())}, headers=admin.auth_header
    )

    assert response.status_code == 422
