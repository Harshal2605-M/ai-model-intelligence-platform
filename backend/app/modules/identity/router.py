"""Identity HTTP routes (API_CONTRACTS.md 7.7-7.8). Thin: parse, call a service, render."""

import uuid
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Cookie, Depends, Request, Response

from app.config import Settings
from app.core.exceptions import AppError
from app.core.responses import success_envelope
from app.modules.identity.dependencies import (
    AuthServiceDep,
    ClientIp,
    CurrentPrincipal,
    PlatformAdmin,
    PlatformRoleServiceDep,
    enforce_trusted_origin,
    get_app_settings,
)
from app.modules.identity.models import PlatformRole, User
from app.modules.identity.schemas import (
    AssignPlatformRoleRequest,
    EmailVerified,
    LoginRequest,
    PlatformRoleAssignment,
    PlatformRoleList,
    PlatformRoleOut,
    RegisterRequest,
    ResendVerificationAccepted,
    ResendVerificationRequest,
    TokenResponse,
    UserProfile,
    VerifyEmailRequest,
)
from app.modules.identity.service import AuthService, IssuedTokens, utc_now
from app.shared.schemas import ErrorEnvelope, SuccessEnvelope

REFRESH_COOKIE_NAME = "refresh_token"

AppSettings = Annotated[Settings, Depends(get_app_settings)]
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)]


# OpenAPI documentation of responses ---------------------------------------------
#
# Documentation only: these describe what the handlers and the global exception
# handlers already return; they do not change behaviour.

_ERROR_DESCRIPTIONS: dict[HTTPStatus, str] = {
    HTTPStatus.BAD_REQUEST: "Invalid request; see `error.code` (`INVALID_VERIFICATION_TOKEN`).",
    HTTPStatus.UNAUTHORIZED: (
        "Not authenticated: `UNAUTHENTICATED`, or `REFRESH_TOKEN_REUSED` on refresh."
    ),
    HTTPStatus.FORBIDDEN: "`FORBIDDEN` (permission or origin check) or `EMAIL_NOT_VERIFIED`.",
    HTTPStatus.NOT_FOUND: "`RESOURCE_NOT_FOUND`.",
    HTTPStatus.CONFLICT: "`CONFLICT` or `EMAIL_ALREADY_REGISTERED`.",
    HTTPStatus.UNPROCESSABLE_ENTITY: (
        "`VALIDATION_ERROR`: one `details` item per invalid field. Input values are never echoed."
    ),
    HTTPStatus.TOO_MANY_REQUESTS: "`RATE_LIMITED`.",
    HTTPStatus.SERVICE_UNAVAILABLE: (
        "`DEPENDENCY_UNAVAILABLE`: the rate-limit store is unreachable, or email delivery "
        "is not configured."
    ),
}

_RETRY_AFTER = {
    "Retry-After": {
        "description": "Seconds until the rate-limit window resets.",
        "schema": {"type": "integer"},
    }
}
_WWW_AUTHENTICATE = {"WWW-Authenticate": {"description": "`Bearer`.", "schema": {"type": "string"}}}
_NO_STORE = {"Cache-Control": {"description": "`no-store`.", "schema": {"type": "string"}}}
_SET_REFRESH_COOKIE = {
    "Set-Cookie": {
        "description": (
            "`refresh_token=<opaque token>; HttpOnly; SameSite=Strict; Path=/api/v1/auth; "
            "Max-Age=<seconds until the session family expires>`, plus `Secure` outside "
            "development. The token is never returned in the body."
        ),
        "schema": {"type": "string"},
    }
}
_CLEAR_REFRESH_COOKIE = {
    "Set-Cookie": {
        "description": (
            '`refresh_token=""; Max-Age=0` with the same Path, SameSite, HttpOnly and '
            "Secure attributes, which removes the refresh cookie."
        ),
        "schema": {"type": "string"},
    }
}


def _responses(
    *errors: HTTPStatus,
    bearer: bool = False,
    headers: dict[HTTPStatus, dict[str, Any]] | None = None,
) -> dict[int | str, dict[str, Any]]:
    """OpenAPI `responses`: error envelopes for `errors`, plus documented headers."""
    responses: dict[int | str, dict[str, Any]] = {}
    for status in errors:
        entry: dict[str, Any] = {
            "model": ErrorEnvelope,
            "description": _ERROR_DESCRIPTIONS[status],
        }
        error_headers: dict[str, Any] = {}
        if status is HTTPStatus.TOO_MANY_REQUESTS:
            error_headers |= _RETRY_AFTER
        if status is HTTPStatus.UNAUTHORIZED and bearer:
            error_headers |= _WWW_AUTHENTICATE
        if error_headers:
            entry["headers"] = error_headers
        responses[status.value] = entry
    for status, extra in (headers or {}).items():
        entry = responses.setdefault(status.value, {})
        entry["headers"] = {**entry.get("headers", {}), **extra}
    return responses


# Refresh cookie -------------------------------------------------------------


def _cookie_options(settings: Settings) -> dict[str, Any]:
    return {
        "path": f"{settings.api_v1_prefix}/auth",
        "secure": not settings.is_development,
        "httponly": True,
        "samesite": "strict",
    }


def _set_refresh_cookie(response: Response, settings: Settings, tokens: IssuedTokens) -> None:
    max_age = int((tokens.refresh_token_expires_at - utc_now()).total_seconds())
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        tokens.refresh_token,
        max_age=max(max_age, 0),
        **_cookie_options(settings),
    )
    # Token responses must never be cached by browsers or proxies.
    response.headers["Cache-Control"] = "no-store"


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(REFRESH_COOKIE_NAME, **_cookie_options(settings))


def _cleared_cookie_header(settings: Settings) -> dict[str, str]:
    """A `Set-Cookie` header that clears the cookie, for attaching to error responses."""
    scratch = Response()
    _clear_refresh_cookie(scratch, settings)
    return {"set-cookie": scratch.headers["set-cookie"]}


def _token_response(tokens: IssuedTokens) -> TokenResponse:
    return TokenResponse(
        access_token=tokens.access_token, expires_in=tokens.access_token_expires_in
    )


def _profile(user: User, auth: AuthService) -> UserProfile:
    return UserProfile(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        email_verified_at=user.email_verified_at,
        platform_roles=auth.profile_roles(user.id),
        created_at=user.created_at,
    )


# Authentication ---------------------------------------------------------------

auth_router = APIRouter(prefix="/auth", tags=["auth"])


@auth_router.post(
    "/register",
    operation_id="registerUser",
    summary="Register an account",
    status_code=HTTPStatus.CREATED,
    response_model=SuccessEnvelope[UserProfile],
    responses=_responses(
        HTTPStatus.CONFLICT,
        HTTPStatus.UNPROCESSABLE_ENTITY,
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.SERVICE_UNAVAILABLE,
    ),
)
def register(
    body: RegisterRequest, request: Request, auth: AuthServiceDep, ip: ClientIp
) -> SuccessEnvelope[UserProfile]:
    user = auth.register(
        email=body.email,
        password=body.password.get_secret_value(),
        full_name=body.full_name,
        client_ip=ip,
    )
    return success_envelope(_profile(user, auth), request)


@auth_router.post(
    "/verify-email",
    operation_id="verifyEmail",
    summary="Verify an email address with a single-use token",
    response_model=SuccessEnvelope[EmailVerified],
    responses=_responses(
        HTTPStatus.BAD_REQUEST,
        HTTPStatus.UNPROCESSABLE_ENTITY,
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.SERVICE_UNAVAILABLE,
    ),
)
def verify_email(
    body: VerifyEmailRequest, request: Request, auth: AuthServiceDep, ip: ClientIp
) -> SuccessEnvelope[EmailVerified]:
    verified_at = auth.verify_email(token=body.token, client_ip=ip)
    return success_envelope(EmailVerified(email_verified_at=verified_at), request)


@auth_router.post(
    "/resend-verification",
    operation_id="resendVerification",
    summary="Send a new verification email",
    response_model=SuccessEnvelope[ResendVerificationAccepted],
    responses=_responses(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.SERVICE_UNAVAILABLE,
    ),
)
def resend_verification(
    body: ResendVerificationRequest, request: Request, auth: AuthServiceDep, ip: ClientIp
) -> SuccessEnvelope[ResendVerificationAccepted]:
    auth.resend_verification(email=body.email, client_ip=ip)
    return success_envelope(ResendVerificationAccepted(), request)


@auth_router.post(
    "/login",
    operation_id="login",
    summary="Log in and start a session",
    response_model=SuccessEnvelope[TokenResponse],
    dependencies=[Depends(enforce_trusted_origin)],
    responses=_responses(
        HTTPStatus.UNAUTHORIZED,
        HTTPStatus.FORBIDDEN,
        HTTPStatus.UNPROCESSABLE_ENTITY,
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.SERVICE_UNAVAILABLE,
        headers={HTTPStatus.OK: _SET_REFRESH_COOKIE | _NO_STORE},
    ),
)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    auth: AuthServiceDep,
    settings: AppSettings,
    ip: ClientIp,
) -> SuccessEnvelope[TokenResponse]:
    tokens = auth.login(email=body.email, password=body.password.get_secret_value(), client_ip=ip)
    _set_refresh_cookie(response, settings, tokens)
    return success_envelope(_token_response(tokens), request)


@auth_router.post(
    "/refresh",
    operation_id="refreshSession",
    summary="Rotate the refresh token and issue a new access token",
    response_model=SuccessEnvelope[TokenResponse],
    dependencies=[Depends(enforce_trusted_origin)],
    responses=_responses(
        HTTPStatus.UNAUTHORIZED,
        HTTPStatus.FORBIDDEN,
        HTTPStatus.UNPROCESSABLE_ENTITY,
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.SERVICE_UNAVAILABLE,
        headers={
            HTTPStatus.OK: _SET_REFRESH_COOKIE | _NO_STORE,
            HTTPStatus.UNAUTHORIZED: _CLEAR_REFRESH_COOKIE,
        },
    ),
)
def refresh(
    request: Request,
    response: Response,
    auth: AuthServiceDep,
    settings: AppSettings,
    refresh_token: RefreshCookie = None,
) -> SuccessEnvelope[TokenResponse]:
    try:
        tokens = auth.refresh(refresh_token)
    except AppError as exc:
        if exc.status_code == HTTPStatus.UNAUTHORIZED:
            # The cookie is useless now; tell the browser to drop it.
            exc.headers = {**(exc.headers or {}), **_cleared_cookie_header(settings)}
        raise
    _set_refresh_cookie(response, settings, tokens)
    return success_envelope(_token_response(tokens), request)


@auth_router.post(
    "/logout",
    operation_id="logout",
    summary="End the current session",
    status_code=HTTPStatus.NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(enforce_trusted_origin)],
    responses=_responses(
        HTTPStatus.UNAUTHORIZED,
        HTTPStatus.FORBIDDEN,
        bearer=True,
        headers={HTTPStatus.NO_CONTENT: _CLEAR_REFRESH_COOKIE},
    ),
)
def logout(principal: CurrentPrincipal, auth: AuthServiceDep, settings: AppSettings) -> Response:
    auth.logout(principal)
    response = Response(status_code=HTTPStatus.NO_CONTENT)
    _clear_refresh_cookie(response, settings)
    return response


@auth_router.get(
    "/me",
    operation_id="getCurrentUser",
    summary="Current user profile",
    response_model=SuccessEnvelope[UserProfile],
    responses=_responses(HTTPStatus.UNAUTHORIZED, bearer=True),
)
def me(
    principal: CurrentPrincipal, request: Request, auth: AuthServiceDep
) -> SuccessEnvelope[UserProfile]:
    return success_envelope(_profile(principal.user, auth), request)


# Platform roles -----------------------------------------------------------------

platform_role_router = APIRouter(tags=["platform-roles"])


def _role_out(role: PlatformRole) -> PlatformRoleOut:
    return PlatformRoleOut(id=role.id, name=role.name, description=role.description)


@platform_role_router.get(
    "/platform/roles",
    operation_id="listPlatformRoles",
    summary="List platform roles",
    response_model=SuccessEnvelope[PlatformRoleList],
    responses=_responses(HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN, bearer=True),
)
def list_platform_roles(
    _admin: PlatformAdmin, request: Request, roles: PlatformRoleServiceDep
) -> SuccessEnvelope[PlatformRoleList]:
    items = [_role_out(role) for role in roles.list_roles()]
    return success_envelope(PlatformRoleList(items=items), request)


@platform_role_router.post(
    "/users/{user_id}/platform-roles",
    operation_id="assignPlatformRole",
    summary="Assign a platform role to a user",
    status_code=HTTPStatus.CREATED,
    response_model=SuccessEnvelope[PlatformRoleAssignment],
    responses=_responses(
        HTTPStatus.UNAUTHORIZED,
        HTTPStatus.FORBIDDEN,
        HTTPStatus.NOT_FOUND,
        HTTPStatus.CONFLICT,
        HTTPStatus.UNPROCESSABLE_ENTITY,
        bearer=True,
    ),
)
def assign_platform_role(
    user_id: uuid.UUID,
    body: AssignPlatformRoleRequest,
    admin: PlatformAdmin,
    request: Request,
    roles: PlatformRoleServiceDep,
) -> SuccessEnvelope[PlatformRoleAssignment]:
    result = roles.assign(actor=admin, user_id=user_id, role_id=body.role_id)
    data = PlatformRoleAssignment(
        user_id=result.assignment.user_id,
        role=_role_out(result.role),
        assigned_at=result.assignment.assigned_at,
        assigned_by=result.assignment.assigned_by,
    )
    return success_envelope(data, request)


@platform_role_router.delete(
    "/users/{user_id}/platform-roles/{role_id}",
    operation_id="revokePlatformRole",
    summary="Revoke a platform role from a user",
    status_code=HTTPStatus.NO_CONTENT,
    response_class=Response,
    responses=_responses(
        HTTPStatus.UNAUTHORIZED,
        HTTPStatus.FORBIDDEN,
        HTTPStatus.NOT_FOUND,
        HTTPStatus.CONFLICT,
        HTTPStatus.UNPROCESSABLE_ENTITY,
        bearer=True,
    ),
)
def revoke_platform_role(
    user_id: uuid.UUID, role_id: uuid.UUID, admin: PlatformAdmin, roles: PlatformRoleServiceDep
) -> Response:
    roles.revoke(actor=admin, user_id=user_id, role_id=role_id)
    return Response(status_code=HTTPStatus.NO_CONTENT)
