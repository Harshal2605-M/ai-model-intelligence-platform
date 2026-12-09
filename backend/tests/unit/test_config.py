from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from app.config import AppEnvironment, Settings, get_settings, is_placeholder_secret
from app.main import create_app
from tests.helpers import (
    TEST_SECRET_KEY,
    UNREACHABLE_DATABASE_URL,
    UNREACHABLE_REDIS_URL,
    make_settings,
)

ENV_EXAMPLE_PLACEHOLDER = "replace-with-a-secure-random-secret"
NON_DEVELOPMENT = ["test", "staging", "production"]


@pytest.fixture
def clean_settings_cache() -> Iterator[None]:
    """Reset the cached settings around tests that load them from the environment."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_development_allows_debug_and_placeholder_secret() -> None:
    settings = make_settings(app_env="development", debug=True, secret_key=ENV_EXAMPLE_PLACEHOLDER)

    assert settings.app_env is AppEnvironment.DEVELOPMENT
    assert settings.debug is True
    assert settings.has_placeholder_secret_key is True


@pytest.mark.parametrize("app_env", NON_DEVELOPMENT)
def test_non_development_accepts_safe_settings(app_env: str) -> None:
    settings = make_settings(app_env=app_env, debug=False, secret_key=TEST_SECRET_KEY)

    assert settings.app_env.value == app_env
    assert settings.has_placeholder_secret_key is False


@pytest.mark.parametrize("app_env", NON_DEVELOPMENT)
def test_non_development_rejects_debug(app_env: str) -> None:
    with pytest.raises(ValidationError, match="DEBUG must be false"):
        make_settings(app_env=app_env, debug=True)


@pytest.mark.parametrize("app_env", NON_DEVELOPMENT)
@pytest.mark.parametrize(
    "secret",
    [
        ENV_EXAMPLE_PLACEHOLDER,
        "",
        "changeme",
        "short-secret",
        "REPLACE-WITH-something-long-enough-00000",
    ],
)
def test_non_development_rejects_placeholder_or_weak_secret(app_env: str, secret: str) -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY must be a non-placeholder"):
        make_settings(app_env=app_env, secret_key=secret)


def test_validation_error_does_not_echo_secret_value() -> None:
    weak_but_identifiable = "replace-with-UNIQUE-MARKER-9f8e7d"

    with pytest.raises(ValidationError) as exc_info:
        make_settings(app_env="production", secret_key=weak_but_identifiable)

    assert "UNIQUE-MARKER" not in str(exc_info.value)


def test_secret_key_is_masked_in_repr() -> None:
    settings = make_settings()

    assert TEST_SECRET_KEY not in repr(settings)
    assert TEST_SECRET_KEY not in str(settings.model_dump())


def test_secret_key_is_required() -> None:
    with pytest.raises(ValidationError, match="secret_key"):
        Settings(_env_file=None, app_env="development")  # type: ignore[call-arg]


def test_unknown_environment_is_rejected() -> None:
    with pytest.raises(ValidationError, match="app_env"):
        make_settings(app_env="prod")


@pytest.mark.parametrize("prefix", ["api/v1", "/api/v1/", "", "/API/V1", "/api v1"])
def test_invalid_api_prefix_is_rejected(prefix: str) -> None:
    with pytest.raises(ValidationError, match="api_v1_prefix"):
        make_settings(api_v1_prefix=prefix)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (ENV_EXAMPLE_PLACEHOLDER, True),
        ("  changeme  ", True),
        ("x" * 31, True),
        (TEST_SECRET_KEY, False),
    ],
)
def test_is_placeholder_secret(value: str, expected: bool) -> None:
    assert is_placeholder_secret(value) is expected


@pytest.mark.usefixtures("clean_settings_cache")
def test_settings_load_from_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
    monkeypatch.setenv("API_V1_PREFIX", "/api/v1")
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    monkeypatch.setenv("REDIS_URL", UNREACHABLE_REDIS_URL)

    settings = get_settings()

    assert settings.app_env is AppEnvironment.PRODUCTION
    assert settings.secret_key.get_secret_value() == TEST_SECRET_KEY
    assert settings.database_url.get_secret_value() == UNREACHABLE_DATABASE_URL
    assert settings.redis_url.get_secret_value() == UNREACHABLE_REDIS_URL


@pytest.mark.usefixtures("clean_settings_cache")
@pytest.mark.parametrize(
    ("debug", "secret"),
    [("true", TEST_SECRET_KEY), ("false", ENV_EXAMPLE_PLACEHOLDER)],
)
def test_production_startup_fails_with_unsafe_environment(
    monkeypatch: pytest.MonkeyPatch, debug: str, secret: str
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEBUG", debug)
    monkeypatch.setenv("SECRET_KEY", secret)
    # Valid dependency URLs, so the failure is caused only by the unsafe setting.
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    monkeypatch.setenv("REDIS_URL", UNREACHABLE_REDIS_URL)

    with pytest.raises(ValidationError, match=r"DEBUG must be false|SECRET_KEY must be"):
        create_app()
