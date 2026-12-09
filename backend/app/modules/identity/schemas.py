"""Request and response models for identity routes (API_CONTRACTS.md 7.7-7.8)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
)

from app.core.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH


def normalize_email(value: str) -> str:
    """Trim and lower-case (DECISIONS.md T3-D7)."""
    return value.strip().lower()


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


# Validated as an email address, then normalized. Login uses the same type, so the
# lookup key always matches what registration stored.
NormalizedEmail = Annotated[EmailStr, BeforeValidator(_strip), AfterValidator(normalize_email)]

# SecretStr keeps the password out of repr() and logs.
Password = Annotated[
    SecretStr, Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
]
# Login does not re-apply the length policy: a wrong-length password simply fails,
# with the same message as any other wrong password. The upper bound still caps
# hashing work.
LoginPassword = Annotated[SecretStr, Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)]

FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
OpaqueToken = Annotated[str, StringConstraints(min_length=1, max_length=256)]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RegisterRequest(_Request):
    email: NormalizedEmail
    password: Password
    full_name: FullName


class VerifyEmailRequest(_Request):
    token: OpaqueToken


class ResendVerificationRequest(_Request):
    email: NormalizedEmail


class LoginRequest(_Request):
    email: NormalizedEmail
    password: LoginPassword


class AssignPlatformRoleRequest(_Request):
    role_id: uuid.UUID


class UserProfile(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    email_verified_at: datetime | None
    platform_roles: list[str]
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - the OAuth token type
    expires_in: int = Field(description="Access-token lifetime in seconds.")


class EmailVerified(BaseModel):
    email_verified_at: datetime


class ResendVerificationAccepted(BaseModel):
    message: str = (
        "If an unverified account exists for this email, a verification email has been sent."
    )


class PlatformRoleOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None


class PlatformRoleList(BaseModel):
    items: list[PlatformRoleOut]


class PlatformRoleAssignment(BaseModel):
    user_id: uuid.UUID
    role: PlatformRoleOut
    assigned_at: datetime
    assigned_by: uuid.UUID | None
