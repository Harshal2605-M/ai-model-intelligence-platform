"""Identity use cases. Routes and the CLI call these; they hold no business rules.

Each public method is one unit of work: it commits on success. Raw passwords and
tokens are never stored, logged or put in audit events.
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import NoReturn

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.exceptions import AppError, ErrorCode
from app.core.security import (
    InvalidAccessTokenError,
    PasswordHasher,
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_opaque_token,
)
from app.infrastructure.email import EmailDeliveryError, EmailMessage, EmailSender
from app.infrastructure.rate_limit import RateLimiter
from app.modules.identity.enums import AuditAction, AuditResource, PlatformRoleName, RateLimits
from app.modules.identity.models import (
    EmailVerificationToken,
    PlatformRole,
    RefreshSession,
    User,
    UserPlatformRole,
)
from app.modules.identity.repository import IdentityRepository
from app.modules.reporting.service import AuditService

logger = logging.getLogger("app.identity")

INVALID_CREDENTIALS_MESSAGE = "Invalid email or password."


def utc_now() -> datetime:
    return datetime.now(UTC)


# Errors -------------------------------------------------------------------


def unauthenticated(message: str | None = None) -> AppError:
    return AppError(ErrorCode.UNAUTHENTICATED, status_code=401, message=message)


def forbidden() -> AppError:
    return AppError(ErrorCode.FORBIDDEN, status_code=403)


def not_found() -> AppError:
    return AppError(ErrorCode.RESOURCE_NOT_FOUND, status_code=404)


class RefreshTokenReusedError(AppError):
    def __init__(self) -> None:
        super().__init__(ErrorCode.REFRESH_TOKEN_REUSED, status_code=401)


class EmailDeliveryNotConfiguredError(AppError):
    def __init__(self) -> None:
        super().__init__(ErrorCode.DEPENDENCY_UNAVAILABLE, status_code=503)


class BootstrapRefusedError(Exception):
    """The admin bootstrap preconditions are not met. The message is safe to print."""


# Results ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated caller of one request."""

    user: User
    session_id: uuid.UUID
    platform_roles: frozenset[str]

    @property
    def is_platform_admin(self) -> bool:
        return PlatformRoleName.PLATFORM_ADMIN in self.platform_roles


@dataclass(frozen=True, slots=True)
class IssuedTokens:
    access_token: str
    access_token_expires_in: int
    # Only ever placed in the HttpOnly cookie; never in a response body.
    refresh_token: str
    refresh_token_expires_at: datetime


@dataclass(frozen=True, slots=True)
class RoleAssignment:
    assignment: UserPlatformRole
    role: PlatformRole


# Authentication -----------------------------------------------------------


class AuthService:
    def __init__(
        self,
        *,
        session: Session,
        settings: Settings,
        password_hasher: PasswordHasher,
        rate_limiter: RateLimiter,
        email_sender: EmailSender | None,
        audit: AuditService,
    ) -> None:
        self._session = session
        self._repo = IdentityRepository(session)
        self._settings = settings
        self._hasher = password_hasher
        self._rate_limiter = rate_limiter
        self._email_sender = email_sender
        self._audit = audit

    # Registration and verification -------------------------------------

    def register(self, *, email: str, password: str, full_name: str, client_ip: str) -> User:
        self._rate_limiter.hit(RateLimits.REGISTER, client_ip)
        email_sender = self._require_email_sender()
        if self._repo.get_user_by_email(email) is not None:
            raise AppError(ErrorCode.EMAIL_ALREADY_REGISTERED, status_code=409)

        user = User(
            id=uuid.uuid4(),
            email=email,
            password_hash=self._hasher.hash(password),
            full_name=full_name,
        )
        standard_role = self._repo.get_role_by_name(PlatformRoleName.STANDARD_USER)
        try:
            # Flush the user first: the role row and token reference it by foreign key.
            self._repo.add(user)
            self._session.flush()
            self._repo.add(UserPlatformRole(user_id=user.id, role_id=standard_role.id))
            raw_token = self._add_verification_token(user.id)
            self._audit.record(
                self._session,
                action=AuditAction.USER_REGISTERED,
                resource_type=AuditResource.USER,
                resource_id=user.id,
                user_id=user.id,
                new_values={
                    "full_name": full_name,
                    "platform_roles": [PlatformRoleName.STANDARD_USER],
                },
            )
            self._session.commit()
        except IntegrityError:
            # A concurrent registration for the same email won the race.
            self._session.rollback()
            raise AppError(ErrorCode.EMAIL_ALREADY_REGISTERED, status_code=409) from None

        # Sent after commit, so an email never refers to an account that was rolled
        # back. If delivery fails the account exists and resend can be used.
        self._send_verification_email(email_sender, user.email, raw_token)
        return user

    def verify_email(self, *, token: str, client_ip: str) -> datetime:
        self._rate_limiter.hit(RateLimits.VERIFY_EMAIL, client_ip)
        now = utc_now()
        row = self._repo.get_verification_token_for_update(hash_opaque_token(token))
        # Unknown, consumed and expired tokens are deliberately indistinguishable.
        if row is None or row.consumed_at is not None or row.expires_at <= now:
            raise AppError(ErrorCode.INVALID_VERIFICATION_TOKEN, status_code=400)
        user = self._repo.get_user(row.user_id)
        if user is None:  # pragma: no cover - prevented by the foreign key
            raise AppError(ErrorCode.INVALID_VERIFICATION_TOKEN, status_code=400)

        row.consumed_at = now
        if user.email_verified_at is None:
            user.email_verified_at = now
            self._audit.record(
                self._session,
                action=AuditAction.EMAIL_VERIFIED,
                resource_type=AuditResource.USER,
                resource_id=user.id,
                user_id=user.id,
            )
        verified_at = user.email_verified_at
        self._session.commit()
        return verified_at

    def resend_verification(self, *, email: str, client_ip: str) -> None:
        """Issue a new token for an existing unverified account; otherwise do nothing.

        The caller returns the same response in every case, so this endpoint cannot
        be used to discover which emails are registered.
        """
        self._rate_limiter.hit(RateLimits.RESEND_VERIFICATION, f"{email}\n{client_ip}")
        email_sender = self._require_email_sender()
        user = self._repo.get_user_by_email(email)
        if user is None or user.email_verified_at is not None or not user.is_active:
            return
        raw_token = self._add_verification_token(user.id)
        self._session.commit()
        self._send_verification_email(email_sender, user.email, raw_token)

    # Sessions ------------------------------------------------------------

    def login(self, *, email: str, password: str, client_ip: str) -> IssuedTokens:
        self._rate_limiter.hit(RateLimits.LOGIN, f"{email}\n{client_ip}")
        user = self._repo.get_user_by_email(email)
        if user is None:
            self._hasher.verify_dummy(password)
            raise unauthenticated(INVALID_CREDENTIALS_MESSAGE)
        if not self._hasher.verify(user.password_hash, password) or not user.is_active:
            raise unauthenticated(INVALID_CREDENTIALS_MESSAGE)
        # Only reachable with the correct password, so it reveals nothing to a guesser.
        if self._settings.auth_require_email_verification and user.email_verified_at is None:
            raise AppError(ErrorCode.EMAIL_NOT_VERIFIED, status_code=403)

        if self._hasher.needs_rehash(user.password_hash):
            user.password_hash = self._hasher.hash(password)
        now = utc_now()
        user.last_login_at = now
        family_id = uuid.uuid4()
        refresh_session, raw_refresh = self._new_refresh_session(
            user_id=user.id,
            family_id=family_id,
            expires_at=now + timedelta(days=self._settings.refresh_token_expire_days),
        )
        self._audit.record(
            self._session,
            action=AuditAction.LOGIN_SUCCEEDED,
            resource_type=AuditResource.REFRESH_SESSION,
            resource_id=refresh_session.id,
            user_id=user.id,
            metadata={"family_id": str(family_id)},
        )
        self._session.commit()
        return self._issue(user.id, refresh_session, raw_refresh, now)

    def refresh(self, refresh_token: str | None) -> IssuedTokens:
        """Rotate a refresh token. Presenting an already-rotated token revokes its family."""
        if not refresh_token:
            raise unauthenticated()
        current = self._repo.get_session_by_token_hash_for_update(hash_opaque_token(refresh_token))
        if current is None:
            raise unauthenticated()
        # "Per session" is per family: the session row changes on every rotation.
        self._rate_limiter.hit(RateLimits.REFRESH, str(current.family_id))
        now = utc_now()

        if current.revoked_at is not None:
            if current.replaced_by_session_id is not None:
                self._revoke_family_after_reuse(current, now)
            raise unauthenticated()
        if current.expires_at <= now:
            raise unauthenticated()
        user = self._repo.get_user(current.user_id)
        if user is None or not user.is_active:
            raise unauthenticated()

        replacement, raw_refresh = self._new_refresh_session(
            user_id=user.id,
            family_id=current.family_id,
            # Rotation never extends the family's hard expiry (T3-D5).
            expires_at=current.expires_at,
        )
        current.revoked_at = now
        current.last_used_at = now
        current.replaced_by_session_id = replacement.id
        self._session.commit()
        return self._issue(user.id, replacement, raw_refresh, now)

    def logout(self, principal: Principal) -> None:
        refresh_session = self._repo.get_session(principal.session_id)
        if refresh_session is not None and refresh_session.revoked_at is None:
            refresh_session.revoked_at = utc_now()
        self._audit.record(
            self._session,
            action=AuditAction.LOGGED_OUT,
            resource_type=AuditResource.REFRESH_SESSION,
            resource_id=principal.session_id,
            user_id=principal.user.id,
        )
        self._session.commit()

    def authenticate(self, access_token: str) -> Principal:
        """Validate an access token and the session and user behind it (T3-D4)."""
        try:
            claims = decode_access_token(
                access_token, secret_key=self._settings.secret_key.get_secret_value()
            )
        except InvalidAccessTokenError:
            raise unauthenticated() from None
        refresh_session = self._repo.get_session(claims.session_id)
        if (
            refresh_session is None
            or refresh_session.user_id != claims.user_id
            or refresh_session.revoked_at is not None
            or refresh_session.expires_at <= utc_now()
        ):
            raise unauthenticated()
        user = self._repo.get_user(claims.user_id)
        if user is None or not user.is_active:
            raise unauthenticated()
        return Principal(
            user=user,
            session_id=refresh_session.id,
            platform_roles=frozenset(self._repo.role_names_for_user(user.id)),
        )

    def profile_roles(self, user_id: uuid.UUID) -> list[str]:
        return self._repo.role_names_for_user(user_id)

    # Helpers -------------------------------------------------------------

    def _require_email_sender(self) -> EmailSender:
        if self._email_sender is None:
            raise EmailDeliveryNotConfiguredError
        return self._email_sender

    def _add_verification_token(self, user_id: uuid.UUID) -> str:
        raw_token = generate_opaque_token()
        lifetime = timedelta(hours=self._settings.email_verification_token_expire_hours)
        self._repo.add(
            EmailVerificationToken(
                user_id=user_id,
                token_hash=hash_opaque_token(raw_token),
                expires_at=utc_now() + lifetime,
            )
        )
        return raw_token

    def _send_verification_email(self, sender: EmailSender, recipient: str, token: str) -> None:
        hours = self._settings.email_verification_token_expire_hours
        message = EmailMessage(
            recipient=recipient,
            subject="Verify your email address",
            body=(
                "Use this token to verify your email address:\n\n"
                f"{token}\n\n"
                f"It expires in {hours} hours. "
                "If you did not create an account, ignore this email.\n"
            ),
        )
        try:
            sender.send(message)
        except EmailDeliveryError as exc:
            # The account and token are committed; the user can request a resend.
            # No traceback: it adds nothing here and could include file-system paths.
            logger.error(
                "verification email delivery failed",
                extra={"exception_type": type(exc).__name__},
            )

    def _new_refresh_session(
        self, *, user_id: uuid.UUID, family_id: uuid.UUID, expires_at: datetime
    ) -> tuple[RefreshSession, str]:
        raw_token = generate_opaque_token()
        refresh_session = RefreshSession(
            id=uuid.uuid4(),
            user_id=user_id,
            token_hash=hash_opaque_token(raw_token),
            family_id=family_id,
            expires_at=expires_at,
        )
        self._repo.add(refresh_session)
        # Insert now, so a predecessor can reference it via replaced_by_session_id.
        self._session.flush()
        return refresh_session, raw_token

    def _revoke_family_after_reuse(self, reused: RefreshSession, now: datetime) -> NoReturn:
        revoked = self._repo.revoke_family(reused.family_id, now)
        self._audit.record(
            self._session,
            action=AuditAction.REFRESH_TOKEN_REUSE_DETECTED,
            resource_type=AuditResource.REFRESH_SESSION,
            resource_id=reused.id,
            user_id=reused.user_id,
            metadata={"family_id": str(reused.family_id), "revoked_count": revoked},
        )
        # Committed before raising, so the revocation survives the error response.
        self._session.commit()
        logger.warning(
            "refresh session reuse detected; session family revoked",
            extra={"user_id": str(reused.user_id)},
        )
        raise RefreshTokenReusedError

    def _issue(
        self, user_id: uuid.UUID, refresh_session: RefreshSession, raw_refresh: str, now: datetime
    ) -> IssuedTokens:
        lifetime = timedelta(minutes=self._settings.access_token_expire_minutes)
        access_token = create_access_token(
            secret_key=self._settings.secret_key.get_secret_value(),
            user_id=user_id,
            session_id=refresh_session.id,
            issued_at=now,
            lifetime=lifetime,
        )
        return IssuedTokens(
            access_token=access_token,
            access_token_expires_in=int(lifetime.total_seconds()),
            refresh_token=raw_refresh,
            refresh_token_expires_at=refresh_session.expires_at,
        )


# Platform roles -----------------------------------------------------------


class PlatformRoleService:
    """Platform-role management. Only PLATFORM_ADMIN actors may use it.

    The actor's admin role is checked twice: quickly from the request's principal,
    and again inside the transaction while the PLATFORM_ADMIN assignments are
    locked. The second check means an administrator demoted by a concurrent
    request cannot finish a role change that was already in flight.
    """

    def __init__(self, *, session: Session, audit: AuditService) -> None:
        self._session = session
        self._repo = IdentityRepository(session)
        self._audit = audit

    def list_roles(self) -> list[PlatformRole]:
        return list(self._repo.list_roles())

    def assign(self, *, actor: Principal, user_id: uuid.UUID, role_id: uuid.UUID) -> RoleAssignment:
        _require_admin(actor)
        admin_role = self._repo.get_role_by_name(PlatformRoleName.PLATFORM_ADMIN)
        # Shared lock: concurrent assignments do not block each other, but a
        # concurrent PLATFORM_ADMIN revocation (exclusive lock) is serialized.
        self._lock_admin_holders(actor, admin_role, exclusive=False)
        user = self._repo.get_user(user_id)
        role = self._repo.get_role(role_id)
        if user is None or role is None:
            raise not_found()
        if self._repo.get_assignment(user_id, role_id) is not None:
            raise AppError(ErrorCode.CONFLICT, status_code=409)

        assignment = UserPlatformRole(
            user_id=user_id, role_id=role_id, assigned_at=utc_now(), assigned_by=actor.user.id
        )
        self._repo.add(assignment)
        self._audit.record(
            self._session,
            action=AuditAction.PLATFORM_ROLE_ASSIGNED,
            resource_type=AuditResource.USER_PLATFORM_ROLE,
            resource_id=user_id,
            user_id=actor.user.id,
            new_values={"role": role.name},
        )
        try:
            self._session.commit()
        except IntegrityError:
            # A concurrent request assigned the same role first.
            self._session.rollback()
            raise AppError(ErrorCode.CONFLICT, status_code=409) from None
        return RoleAssignment(assignment=assignment, role=role)

    def revoke(self, *, actor: Principal, user_id: uuid.UUID, role_id: uuid.UUID) -> None:
        _require_admin(actor)
        admin_role = self._repo.get_role_by_name(PlatformRoleName.PLATFORM_ADMIN)
        role = self._repo.get_role(role_id)
        if role is None:
            raise not_found()
        revoking_admin = role.id == admin_role.id
        # Exclusive when the admin holder set itself changes, so two revocations
        # serialize and the last-admin count below cannot go stale.
        holders = self._lock_admin_holders(actor, admin_role, exclusive=revoking_admin)
        if revoking_admin:
            if not any(holder.user_id == user_id for holder in holders):
                raise not_found()
            if len(holders) <= 1:
                raise AppError(
                    ErrorCode.CONFLICT,
                    status_code=409,
                    message="The last platform administrator cannot be removed.",
                )
        assignment = self._repo.get_assignment(user_id, role_id)
        if assignment is None:
            raise not_found()
        self._session.delete(assignment)
        self._audit.record(
            self._session,
            action=AuditAction.PLATFORM_ROLE_REVOKED,
            resource_type=AuditResource.USER_PLATFORM_ROLE,
            resource_id=user_id,
            user_id=actor.user.id,
            old_values={"role": role.name},
        )
        self._session.commit()

    def _lock_admin_holders(
        self, actor: Principal, admin_role: PlatformRole, *, exclusive: bool
    ) -> Sequence[UserPlatformRole]:
        """Lock the PLATFORM_ADMIN assignments; refuse if the actor is no longer among them.

        Every role operation takes this lock before any other identity row lock,
        always in the same (user_id) order, so these operations cannot deadlock
        with one another.
        """
        holders = self._repo.lock_role_assignments(admin_role.id, exclusive=exclusive)
        if not any(holder.user_id == actor.user.id for holder in holders):
            raise forbidden()
        return holders


def _require_admin(actor: Principal) -> None:
    # Fast check from the request's principal. The authoritative check is the
    # locked re-check in `_lock_admin_holders`.
    if not actor.is_platform_admin:
        raise forbidden()


# Bootstrap ----------------------------------------------------------------


def bootstrap_platform_admin(
    *,
    session: Session,
    password_hasher: PasswordHasher,
    audit: AuditService,
    email: str,
    password: str,
    full_name: str,
) -> User:
    """Create the first PLATFORM_ADMIN. Refuses if any administrator already exists.

    Inputs must already be validated and normalized by the caller.
    """
    repo = IdentityRepository(session)
    repo.acquire_bootstrap_lock()
    admin_role = repo.get_role_by_name(PlatformRoleName.PLATFORM_ADMIN)
    standard_role = repo.get_role_by_name(PlatformRoleName.STANDARD_USER)
    if repo.any_user_has_role(admin_role.id):
        raise BootstrapRefusedError("A platform administrator already exists.")
    if repo.get_user_by_email(email) is not None:
        raise BootstrapRefusedError("An account with this email already exists.")

    now = utc_now()
    user = User(
        id=uuid.uuid4(),
        email=email,
        password_hash=password_hasher.hash(password),
        full_name=full_name,
        # The operator supplied the address directly; there is no inbox round-trip.
        email_verified_at=now,
    )
    repo.add(user)
    session.flush()
    repo.add(
        UserPlatformRole(user_id=user.id, role_id=standard_role.id, assigned_at=now),
        UserPlatformRole(user_id=user.id, role_id=admin_role.id, assigned_at=now),
    )
    audit.record(
        session,
        action=AuditAction.PLATFORM_ADMIN_BOOTSTRAPPED,
        resource_type=AuditResource.USER,
        resource_id=user.id,
        user_id=None,  # a system action, not performed by a signed-in user
        new_values={
            "full_name": full_name,
            "platform_roles": [PlatformRoleName.PLATFORM_ADMIN, PlatformRoleName.STANDARD_USER],
        },
    )
    session.commit()
    return user
