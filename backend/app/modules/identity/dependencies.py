"""FastAPI dependencies: service construction, the current principal and origin checks."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings
from app.core.exceptions import AppError, ErrorCode
from app.infrastructure.database import DbSession
from app.modules.identity.service import (
    AuthService,
    PlatformRoleService,
    Principal,
    forbidden,
    unauthenticated,
)
from app.modules.reporting.service import AuditService

# auto_error=False: a missing header is reported through our own error envelope.
bearer_scheme = HTTPBearer(
    auto_error=False, bearerFormat="JWT", description="Access token from /auth/login."
)
BEARER_CHALLENGE = {"WWW-Authenticate": "Bearer"}


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_auth_service(request: Request, session: DbSession) -> AuthService:
    state = request.app.state
    return AuthService(
        session=session,
        settings=state.settings,
        password_hasher=state.password_hasher,
        rate_limiter=state.rate_limiter,
        email_sender=state.email_sender,
        audit=AuditService(),
    )


def get_platform_role_service(session: DbSession) -> PlatformRoleService:
    return PlatformRoleService(session=session, audit=AuditService())


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
PlatformRoleServiceDep = Annotated[PlatformRoleService, Depends(get_platform_role_service)]


def client_ip(request: Request) -> str:
    """The TCP peer address, used only as a rate-limit key.

    Forwarded headers are ignored until a trusted-proxy policy is approved
    (DECISIONS.md T3-D13); behind a proxy every client shares the proxy's address.
    """
    return request.client.host if request.client else "unknown"


ClientIp = Annotated[str, Depends(client_ip)]


def get_current_principal(
    auth: AuthServiceDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> Principal:
    if credentials is None:
        raise unauthenticated_with_challenge()
    try:
        return auth.authenticate(credentials.credentials)
    except AppError as exc:
        if exc.code is ErrorCode.UNAUTHENTICATED:
            exc.headers = {**(exc.headers or {}), **BEARER_CHALLENGE}
        raise


def unauthenticated_with_challenge() -> AppError:
    error = unauthenticated()
    error.headers = dict(BEARER_CHALLENGE)
    return error


CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]


def require_platform_admin(principal: CurrentPrincipal) -> Principal:
    if not principal.is_platform_admin:
        raise forbidden()
    return principal


PlatformAdmin = Annotated[Principal, Depends(require_platform_admin)]


def enforce_trusted_origin(request: Request) -> None:
    """CSRF defence for the endpoints that set, use or clear the refresh cookie.

    Browsers send `Origin` and `Sec-Fetch-Site` on these POSTs. A request from an
    untrusted site is refused; non-browser clients that send neither are allowed,
    and the cookie's SameSite=Strict still keeps it off cross-site requests.
    """
    settings = get_app_settings(request)
    if request.headers.get("sec-fetch-site", "").lower() == "cross-site":
        raise forbidden()
    origin = request.headers.get("origin")
    if origin is not None and origin not in settings.auth_allowed_origins:
        raise forbidden()
