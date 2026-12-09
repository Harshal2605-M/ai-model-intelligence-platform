"""Authentication and email settings (app/config.py)."""

import pytest
from pydantic import ValidationError

from tests.helpers import make_settings

SAFE_SECRET = "a-real-looking-secret-key-0123456789abcdef"


def test_auth_defaults() -> None:
    settings = make_settings()

    assert settings.access_token_expire_minutes == 30
    assert settings.refresh_token_expire_days == 7
    assert settings.auth_require_email_verification is True
    assert settings.email_backend is None
    assert settings.auth_allowed_origins == ("http://localhost:5173",)


def test_refresh_family_cannot_exceed_seven_days() -> None:
    with pytest.raises(ValidationError):
        make_settings(refresh_token_expire_days=8)


def test_development_may_disable_email_verification() -> None:
    assert (
        make_settings(auth_require_email_verification=False).auth_require_email_verification
        is False
    )


@pytest.mark.parametrize("environment", ["test", "staging", "production"])
def test_non_development_requires_email_verification(environment: str) -> None:
    with pytest.raises(ValidationError, match="AUTH_REQUIRE_EMAIL_VERIFICATION must be true"):
        make_settings(
            app_env=environment, secret_key=SAFE_SECRET, auth_require_email_verification=False
        )


def test_development_outbox_is_allowed_in_development() -> None:
    assert make_settings(email_backend="development_outbox").email_backend == "development_outbox"


@pytest.mark.parametrize("environment", ["test", "staging", "production"])
def test_development_outbox_is_refused_outside_development(environment: str) -> None:
    with pytest.raises(ValidationError, match="EMAIL_BACKEND=development_outbox is not allowed"):
        make_settings(
            app_env=environment, secret_key=SAFE_SECRET, email_backend="development_outbox"
        )


def test_unknown_email_backend_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(email_backend="smtp")


def test_allowed_origins_parse_from_comma_separated_text() -> None:
    settings = make_settings(auth_allowed_origins="http://localhost:5173, https://app.example.com")

    assert settings.auth_allowed_origins == ("http://localhost:5173", "https://app.example.com")


@pytest.mark.parametrize("origin", ["*", "localhost:5173", "https://app.example.com/"])
def test_invalid_allowed_origins_are_rejected(origin: str) -> None:
    with pytest.raises(ValidationError, match="AUTH_ALLOWED_ORIGINS"):
        make_settings(auth_allowed_origins=origin)


def test_allowed_origins_from_environment_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_ALLOWED_ORIGINS", "http://localhost:5173,https://app.example.com")

    assert make_settings().auth_allowed_origins == (
        "http://localhost:5173",
        "https://app.example.com",
    )
