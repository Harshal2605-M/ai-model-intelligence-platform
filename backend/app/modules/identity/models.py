"""Identity tables (docs/DATABASE_SCHEMA.md: users, platform_roles,
user_platform_roles, refresh_sessions, email_verification_tokens)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, func, true
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database import (
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        # The application normalizes emails (T3-D7); the database refuses any row
        # that bypassed normalization, so uniqueness cannot be evaded by case.
        CheckConstraint("email = lower(btrim(email))", name="email_normalized"),
    )

    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(150))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    email_verified_at: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]


class PlatformRole(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "platform_roles"

    name: Mapped[str] = mapped_column(String(50), unique=True)
    description: Mapped[str | None] = mapped_column(Text)


class UserPlatformRole(Base):
    __tablename__ = "user_platform_roles"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("platform_roles.id"), primary_key=True)
    assigned_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # NULL for assignments made by the system (registration, bootstrap).
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class RefreshSession(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """One row per issued refresh token. Rotation revokes a row and links its successor.

    All rows created from one login share `family_id` and `expires_at`.
    """

    __tablename__ = "refresh_sessions"
    __table_args__ = (
        Index("ix_refresh_sessions_user_id_expires_at", "user_id", "expires_at"),
        Index("ix_refresh_sessions_family_id", "family_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # SHA-256 of the raw token; the raw token is only ever in the client's cookie.
    token_hash: Mapped[str] = mapped_column(String(255), unique=True)
    family_id: Mapped[uuid.UUID]
    expires_at: Mapped[datetime]
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    replaced_by_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("refresh_sessions.id")
    )
    # Left NULL until a retention and trusted-proxy policy is approved (T3-D13).
    ip_address: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)


class EmailVerificationToken(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "email_verification_tokens"
    __table_args__ = (
        Index("ix_email_verification_tokens_user_id_expires_at", "user_id", "expires_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(255), unique=True)
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
