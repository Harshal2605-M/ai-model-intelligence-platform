"""Identity names shared by the service, routes, CLI and tests."""

from enum import StrEnum

from app.infrastructure.rate_limit import RateLimitRule


class PlatformRoleName(StrEnum):
    """Seeded platform roles (migration `af4899ecacca`)."""

    PLATFORM_ADMIN = "PLATFORM_ADMIN"
    STANDARD_USER = "STANDARD_USER"


class AuditAction(StrEnum):
    """Identity actions recorded in `audit_events` (DECISIONS.md interpretation 7)."""

    USER_REGISTERED = "identity.user.registered"
    EMAIL_VERIFIED = "identity.user.email_verified"
    LOGIN_SUCCEEDED = "identity.session.login_succeeded"
    LOGGED_OUT = "identity.session.logged_out"
    REFRESH_TOKEN_REUSE_DETECTED = "identity.session.refresh_token_reuse_detected"  # noqa: S105
    PLATFORM_ROLE_ASSIGNED = "identity.platform_role.assigned"
    PLATFORM_ROLE_REVOKED = "identity.platform_role.revoked"
    PLATFORM_ADMIN_BOOTSTRAPPED = "identity.platform_admin.bootstrapped"


class AuditResource(StrEnum):
    USER = "user"
    REFRESH_SESSION = "refresh_session"
    USER_PLATFORM_ROLE = "user_platform_role"


_MINUTE = 60
_HOUR = 60 * _MINUTE


class RateLimits:
    """Approved limits (DECISIONS.md T3-D14)."""

    LOGIN = RateLimitRule("login", limit=10, window_seconds=15 * _MINUTE)
    REGISTER = RateLimitRule("register", limit=5, window_seconds=_HOUR)
    VERIFY_EMAIL = RateLimitRule("verify_email", limit=10, window_seconds=_HOUR)
    RESEND_VERIFICATION = RateLimitRule("resend_verification", limit=3, window_seconds=_HOUR)
    REFRESH = RateLimitRule("refresh", limit=30, window_seconds=15 * _MINUTE)
