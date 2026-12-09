"""Registration, email verification and resend, against real PostgreSQL and Redis."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.security import hash_opaque_token
from app.infrastructure.email import InMemoryEmailSender
from app.main import close_app_resources
from app.modules.identity.models import EmailVerificationToken, User
from app.modules.reporting.models import AuditEvent
from tests.helpers import api_client, make_settings
from tests.integration.identity.conftest import build_identity_app
from tests.integration.identity.flows import AUTH, PASSWORD, register, token_from_email

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

RESEND_MESSAGE = (
    "If an unverified account exists for this email, a verification email has been sent."
)


async def test_register_creates_standard_user_and_sends_verification(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender, db: Session
) -> None:
    response = await register(client, "  Ada.Lovelace@Example.COM ", full_name=" Ada Lovelace ")

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["email"] == "ada.lovelace@example.com"
    assert data["full_name"] == "Ada Lovelace"
    assert data["email_verified_at"] is None
    assert data["platform_roles"] == ["STANDARD_USER"]
    assert "password" not in response.text
    assert len(outbox.sent) == 1
    assert outbox.sent[0].recipient == "ada.lovelace@example.com"


async def test_password_and_verification_token_are_stored_only_as_hashes(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender, db: Session
) -> None:
    await register(client, "ada@example.com")
    raw_token = token_from_email(outbox)

    user = db.scalars(select(User)).one()
    stored_token = db.scalars(select(EmailVerificationToken)).one()
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash
    assert stored_token.token_hash == hash_opaque_token(raw_token)
    assert stored_token.token_hash != raw_token


async def test_registration_is_audited_without_secrets(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender, db: Session
) -> None:
    await register(client, "ada@example.com")

    event = db.scalars(select(AuditEvent)).one()
    assert event.action == "identity.user.registered"
    assert event.resource_type == "user"
    assert event.user_id == event.resource_id
    assert event.ip_address is None
    stored = f"{event.old_values}{event.new_values}{event.event_metadata}"
    assert PASSWORD not in stored
    assert token_from_email(outbox) not in stored


async def test_duplicate_email_in_any_case_returns_409(client: httpx.AsyncClient) -> None:
    await register(client, "ada@example.com")

    response = await register(client, "ADA@Example.com")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"


@pytest.mark.parametrize(
    "body",
    [
        {"email": "ada@example.com", "password": "x" * 11, "full_name": "Ada"},
        {"email": "ada@example.com", "password": "x" * 129, "full_name": "Ada"},
        {"email": "not-an-email", "password": PASSWORD, "full_name": "Ada"},
        {"email": "ada@example.com", "password": PASSWORD, "full_name": "   "},
        {"email": "ada@example.com", "password": PASSWORD, "full_name": "Ada", "role": "x"},
    ],
)
async def test_invalid_registration_is_rejected_without_echoing_input(
    client: httpx.AsyncClient, body: dict[str, str]
) -> None:
    response = await client.post(f"{AUTH}/register", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert body["password"] not in response.text


async def test_registration_without_email_provider_returns_503_and_writes_nothing(
    identity_settings: Settings, db: Session
) -> None:
    app = build_identity_app(identity_settings, outbox=None)
    try:
        async with api_client(app) as client:
            response = await register(client, "ada@example.com")
    finally:
        close_app_resources(app)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert db.scalar(select(func.count()).select_from(User)) == 0


async def test_verify_email_marks_user_verified_once(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender, db: Session
) -> None:
    await register(client, "ada@example.com")
    token = token_from_email(outbox)

    first = await client.post(f"{AUTH}/verify-email", json={"token": token})
    second = await client.post(f"{AUTH}/verify-email", json={"token": token})

    assert first.status_code == 200
    assert first.json()["data"]["email_verified_at"] is not None
    assert db.scalars(select(User)).one().email_verified_at is not None
    assert second.status_code == 400
    assert second.json()["error"]["code"] == "INVALID_VERIFICATION_TOKEN"
    actions = db.scalars(select(AuditEvent.action)).all()
    assert actions.count("identity.user.email_verified") == 1


async def test_expired_verification_token_is_rejected(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender, db: Session
) -> None:
    await register(client, "ada@example.com")
    db.execute(
        update(EmailVerificationToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    db.commit()

    response = await client.post(f"{AUTH}/verify-email", json={"token": token_from_email(outbox)})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_VERIFICATION_TOKEN"
    assert db.scalars(select(User)).one().email_verified_at is None


async def test_unknown_verification_token_is_rejected(client: httpx.AsyncClient) -> None:
    response = await client.post(f"{AUTH}/verify-email", json={"token": "unknown-token"})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_VERIFICATION_TOKEN"


async def test_resend_response_is_identical_for_every_account_state(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender
) -> None:
    await register(client, "unverified@example.com")
    await register(client, "verified@example.com")
    await client.post(f"{AUTH}/verify-email", json={"token": token_from_email(outbox)})
    sent_before = len(outbox.sent)

    responses = [
        await client.post(f"{AUTH}/resend-verification", json={"email": email})
        for email in ("unknown@example.com", "verified@example.com", "unverified@example.com")
    ]

    assert {response.status_code for response in responses} == {200}
    assert {response.json()["data"]["message"] for response in responses} == {RESEND_MESSAGE}
    # Only the unverified account received a new email.
    assert len(outbox.sent) == sent_before + 1
    assert outbox.sent[-1].recipient == "unverified@example.com"


async def test_resent_token_verifies_the_account(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender
) -> None:
    await register(client, "ada@example.com")
    await client.post(f"{AUTH}/resend-verification", json={"email": "ADA@example.com"})

    response = await client.post(f"{AUTH}/verify-email", json={"token": token_from_email(outbox)})

    assert response.status_code == 200


async def test_production_like_environment_blocks_unverified_login(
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
            await register(client, "ada@example.com")
            response = await client.post(
                f"{AUTH}/login", json={"email": "ada@example.com", "password": PASSWORD}
            )
    finally:
        close_app_resources(app)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"


async def test_development_may_allow_unverified_login_explicitly(
    identity_database_url: str, redis_url: str, outbox: InMemoryEmailSender
) -> None:
    settings = make_settings(
        database_url=identity_database_url,
        redis_url=redis_url,
        auth_require_email_verification=False,
    )
    app = build_identity_app(settings, outbox)
    try:
        async with api_client(app) as client:
            await register(client, "ada@example.com")
            response = await client.post(
                f"{AUTH}/login", json={"email": "ada@example.com", "password": PASSWORD}
            )
    finally:
        close_app_resources(app)

    assert response.status_code == 200
