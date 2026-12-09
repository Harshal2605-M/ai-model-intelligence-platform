"""Database access for identity tables. No business rules live here."""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, select, text, update
from sqlalchemy.orm import Session

from app.modules.identity.enums import PlatformRoleName
from app.modules.identity.models import (
    EmailVerificationToken,
    PlatformRole,
    RefreshSession,
    User,
    UserPlatformRole,
)

# Arbitrary constant identifying the admin-bootstrap advisory lock.
_BOOTSTRAP_LOCK_KEY = 0x7_1D_E7_B0_07


class IdentityRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    # Users ------------------------------------------------------------------

    def get_user(self, user_id: uuid.UUID) -> User | None:
        return self.session.get(User, user_id)

    def get_user_by_email(self, email: str) -> User | None:
        return self.session.scalars(select(User).where(User.email == email)).one_or_none()

    # Platform roles ---------------------------------------------------------

    def list_roles(self) -> Sequence[PlatformRole]:
        return self.session.scalars(select(PlatformRole).order_by(PlatformRole.name)).all()

    def get_role(self, role_id: uuid.UUID) -> PlatformRole | None:
        return self.session.get(PlatformRole, role_id)

    def get_role_by_name(self, name: PlatformRoleName) -> PlatformRole:
        """Seeded roles always exist; a missing one means the database is not migrated."""
        return self.session.scalars(select(PlatformRole).where(PlatformRole.name == name)).one()

    def role_names_for_user(self, user_id: uuid.UUID) -> list[str]:
        statement = (
            select(PlatformRole.name)
            .join(UserPlatformRole, UserPlatformRole.role_id == PlatformRole.id)
            .where(UserPlatformRole.user_id == user_id)
            .order_by(PlatformRole.name)
        )
        return list(self.session.scalars(statement).all())

    def get_assignment(self, user_id: uuid.UUID, role_id: uuid.UUID) -> UserPlatformRole | None:
        return self.session.get(UserPlatformRole, (user_id, role_id))

    def lock_role_assignments(
        self, role_id: uuid.UUID, *, exclusive: bool
    ) -> Sequence[UserPlatformRole]:
        """Lock every assignment of a role and return the current holders.

        `exclusive=True` takes `FOR UPDATE` (for changing the holder set);
        `exclusive=False` takes `FOR SHARE` (for relying on it while other changes
        are made). The two conflict, so a revocation and any operation that
        depends on the holder set serialize.

        Rows are locked in `user_id` order so every transaction acquires them in
        the same order, which prevents lock-order deadlocks between them. Under
        READ COMMITTED a transaction that waited re-reads the rows after the
        holder commits and skips deleted ones, so the result reflects the latest
        committed state.
        """
        statement = (
            select(UserPlatformRole)
            .where(UserPlatformRole.role_id == role_id)
            .order_by(UserPlatformRole.user_id)
            .with_for_update(read=not exclusive)
        )
        return self.session.scalars(statement).all()

    def any_user_has_role(self, role_id: uuid.UUID) -> bool:
        assigned = select(UserPlatformRole).where(UserPlatformRole.role_id == role_id)
        statement = select(assigned.exists())
        return self.session.scalar(statement) is True

    def acquire_bootstrap_lock(self) -> None:
        """Transaction-scoped lock so two bootstrap runs cannot both succeed."""
        self.session.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": _BOOTSTRAP_LOCK_KEY}
        )

    # Refresh sessions -------------------------------------------------------

    def get_session(self, session_id: uuid.UUID) -> RefreshSession | None:
        return self.session.get(RefreshSession, session_id)

    def get_session_by_token_hash_for_update(self, token_hash: str) -> RefreshSession | None:
        statement = (
            select(RefreshSession).where(RefreshSession.token_hash == token_hash).with_for_update()
        )
        return self.session.scalars(statement).one_or_none()

    def revoke_family(self, family_id: uuid.UUID, revoked_at: datetime) -> int:
        """Revoke every still-active session of a family; return how many were revoked."""
        # Session.execute() is typed as returning Result; DML returns a CursorResult.
        result = cast(
            CursorResult[Any],
            self.session.execute(
                update(RefreshSession)
                .where(RefreshSession.family_id == family_id, RefreshSession.revoked_at.is_(None))
                .values(revoked_at=revoked_at)
                .execution_options(synchronize_session="fetch")
            ),
        )
        return int(result.rowcount)

    # Email verification tokens ---------------------------------------------

    def get_verification_token_for_update(self, token_hash: str) -> EmailVerificationToken | None:
        statement = (
            select(EmailVerificationToken)
            .where(EmailVerificationToken.token_hash == token_hash)
            .with_for_update()
        )
        return self.session.scalars(statement).one_or_none()

    def add(self, *rows: object) -> None:
        self.session.add_all(rows)
