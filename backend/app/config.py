"""Application settings loaded from environment variables.

Only settings used by implemented features are declared here; later tasks add
their own (providers, storage, ...) when they are implemented.
Unrelated variables in the environment or `.env` file are ignored.
"""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

# The repository-level `.env` (see `.env.example` at the repository root).
# A missing file is ignored, so containers can rely on real environment variables.
REPOSITORY_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

MIN_SECRET_KEY_LENGTH = 32

# Approved driver: synchronous SQLAlchemy 2.0 with psycopg 3 (docs/DECISIONS.md D6).
DATABASE_DRIVER = "postgresql+psycopg"
REDIS_URL_SCHEMES = ("redis://", "rediss://")

# A refresh-session family expires at most seven days after login (DECISIONS.md T3-D5).
MAX_REFRESH_TOKEN_EXPIRE_DAYS = 7

# Email delivery adapters selectable by configuration. `None` means no provider is
# configured; the development outbox is refused outside development (T3-D3).
EmailBackend = Literal["development_outbox"]

_PLACEHOLDER_SECRET_VALUES = frozenset(
    {
        "replace-with-a-secure-random-secret",
        "changeme",
        "change-me",
        "secret",
        "password",
        "default",
    }
)


class AppEnvironment(StrEnum):
    """Deployment environment. Every value except DEVELOPMENT enforces safe settings."""

    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


def is_placeholder_secret(value: str) -> bool:
    """Return True for empty, short, or well-known placeholder secret values."""
    normalized = value.strip().lower()
    return (
        len(normalized) < MIN_SECRET_KEY_LENGTH
        or normalized in _PLACEHOLDER_SECRET_VALUES
        or normalized.startswith("replace-with")
    )


class Settings(BaseSettings):
    """Validated application configuration."""

    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        # Never echo raw input (which may contain secrets) in validation errors.
        hide_input_in_errors=True,
    )

    app_name: str = Field(default="AI Model Intelligence & Reliability Platform", min_length=1)
    app_env: AppEnvironment = AppEnvironment.DEVELOPMENT
    debug: bool = False
    api_v1_prefix: str = Field(default="/api/v1", pattern=r"^/[a-z0-9_/-]*[a-z0-9]$")
    secret_key: SecretStr

    # Connection URLs may embed credentials, so they are SecretStr: masked in
    # repr/logs and only unwrapped where a client is created.
    database_url: SecretStr
    database_pool_size: int = Field(default=5, ge=1, le=100)
    database_max_overflow: int = Field(default=10, ge=0, le=100)
    database_pool_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    database_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)

    redis_url: SecretStr
    redis_timeout_seconds: float = Field(default=2.0, gt=0, le=60)

    access_token_expire_minutes: int = Field(default=30, ge=1, le=60)
    refresh_token_expire_days: int = Field(
        default=MAX_REFRESH_TOKEN_EXPIRE_DAYS, ge=1, le=MAX_REFRESH_TOKEN_EXPIRE_DAYS
    )
    # Must stay true outside development; development may disable it explicitly.
    auth_require_email_verification: bool = True
    email_verification_token_expire_hours: int = Field(default=24, ge=1, le=72)
    # Browser origins allowed to call the cookie-using auth endpoints. Comma-separated.
    auth_allowed_origins: Annotated[tuple[str, ...], NoDecode] = ("http://localhost:5173",)

    email_backend: EmailBackend | None = None
    email_outbox_dir: Path = Path("storage/email-outbox")

    @field_validator("database_url")
    @classmethod
    def _require_psycopg_postgres_url(cls, value: SecretStr) -> SecretStr:
        # Messages never include the URL, which may contain a password.
        try:
            url = make_url(value.get_secret_value())
        except ArgumentError:
            raise ValueError("DATABASE_URL is not a valid database URL") from None
        if url.drivername != DATABASE_DRIVER:
            raise ValueError(f"DATABASE_URL must use the {DATABASE_DRIVER}:// driver")
        if not url.host or not url.database:
            raise ValueError("DATABASE_URL must include a host and a database name")
        return value

    @field_validator("redis_url")
    @classmethod
    def _require_redis_url(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith(REDIS_URL_SCHEMES):
            raise ValueError("REDIS_URL must start with redis:// or rediss://")
        return value

    @field_validator("auth_allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(part.strip() for part in value.split(",") if part.strip())
        return value

    @field_validator("auth_allowed_origins")
    @classmethod
    def _require_exact_origins(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for origin in value:
            if origin == "*" or not origin.startswith(("http://", "https://")):
                raise ValueError("AUTH_ALLOWED_ORIGINS entries must be http(s) origins, not '*'")
            if origin.endswith("/"):
                raise ValueError("AUTH_ALLOWED_ORIGINS entries must not end with '/'")
        return value

    @property
    def is_development(self) -> bool:
        return self.app_env is AppEnvironment.DEVELOPMENT

    @property
    def has_placeholder_secret_key(self) -> bool:
        return is_placeholder_secret(self.secret_key.get_secret_value())

    @model_validator(mode="after")
    def _enforce_non_development_safety(self) -> Self:
        if self.is_development:
            return self
        problems: list[str] = []
        if self.debug:
            problems.append(f"DEBUG must be false when APP_ENV={self.app_env.value}")
        if self.has_placeholder_secret_key:
            problems.append(
                f"SECRET_KEY must be a non-placeholder value of at least "
                f"{MIN_SECRET_KEY_LENGTH} characters when APP_ENV={self.app_env.value}"
            )
        if not self.auth_require_email_verification:
            problems.append(
                f"AUTH_REQUIRE_EMAIL_VERIFICATION must be true when APP_ENV={self.app_env.value}"
            )
        if self.email_backend == "development_outbox":
            problems.append(
                f"EMAIL_BACKEND=development_outbox is not allowed when APP_ENV={self.app_env.value}"
            )
        if problems:
            raise ValueError("; ".join(problems))
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache settings from the environment; raises if they are invalid."""
    return Settings()
