"""Application errors and the handlers that render them as error envelopes."""

import logging
from collections.abc import Mapping, Sequence
from enum import StrEnum
from http import HTTPStatus

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request
from starlette.responses import Response

from app.core.request_context import request_id_for
from app.core.responses import error_response
from app.shared.schemas import ErrorDetail

logger = logging.getLogger("app.errors")


class ErrorCode(StrEnum):
    """Stable machine-readable error codes. Extend as domain errors are implemented."""

    BAD_REQUEST = "BAD_REQUEST"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    FORBIDDEN = "FORBIDDEN"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    CONFLICT = "CONFLICT"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    UPSTREAM_ERROR = "UPSTREAM_ERROR"
    DEPENDENCY_UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"
    # Identity (API_CONTRACTS.md section 3.1).
    # S105: error-code names, not secrets.
    INVALID_VERIFICATION_TOKEN = "INVALID_VERIFICATION_TOKEN"  # noqa: S105
    REFRESH_TOKEN_REUSED = "REFRESH_TOKEN_REUSED"  # noqa: S105
    EMAIL_NOT_VERIFIED = "EMAIL_NOT_VERIFIED"
    EMAIL_ALREADY_REGISTERED = "EMAIL_ALREADY_REGISTERED"


_CODE_BY_STATUS: dict[int, ErrorCode] = {
    400: ErrorCode.BAD_REQUEST,
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.RESOURCE_NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    409: ErrorCode.CONFLICT,
    413: ErrorCode.PAYLOAD_TOO_LARGE,
    422: ErrorCode.VALIDATION_ERROR,
    429: ErrorCode.RATE_LIMITED,
    500: ErrorCode.INTERNAL_ERROR,
    502: ErrorCode.UPSTREAM_ERROR,
    503: ErrorCode.DEPENDENCY_UNAVAILABLE,
}

_MESSAGE_BY_CODE: dict[ErrorCode, str] = {
    ErrorCode.BAD_REQUEST: "The request is malformed or invalid.",
    ErrorCode.UNAUTHENTICATED: "Authentication is required or the credentials are invalid.",
    ErrorCode.FORBIDDEN: "You do not have permission to perform this action.",
    ErrorCode.RESOURCE_NOT_FOUND: "The requested resource was not found.",
    ErrorCode.METHOD_NOT_ALLOWED: "The HTTP method is not allowed for this resource.",
    ErrorCode.CONFLICT: "The request conflicts with the current state of the resource.",
    ErrorCode.PAYLOAD_TOO_LARGE: "The request body is too large.",
    ErrorCode.VALIDATION_ERROR: "The request failed validation.",
    ErrorCode.RATE_LIMITED: "Too many requests. Retry later.",
    ErrorCode.INTERNAL_ERROR: "An unexpected internal error occurred.",
    ErrorCode.UPSTREAM_ERROR: "An external provider or target returned an error.",
    ErrorCode.DEPENDENCY_UNAVAILABLE: "A required dependency is unavailable.",
    ErrorCode.INVALID_VERIFICATION_TOKEN: "The verification token is invalid or has expired.",
    ErrorCode.REFRESH_TOKEN_REUSED: (
        "The refresh token was already used. All sessions from this login were revoked."
    ),
    ErrorCode.EMAIL_NOT_VERIFIED: "The email address has not been verified.",
    ErrorCode.EMAIL_ALREADY_REGISTERED: "An account with this email address already exists.",
}


def code_for_status(status_code: int) -> ErrorCode:
    if status_code in _CODE_BY_STATUS:
        return _CODE_BY_STATUS[status_code]
    return ErrorCode.INTERNAL_ERROR if status_code >= 500 else ErrorCode.BAD_REQUEST


def default_message(code: ErrorCode) -> str:
    return _MESSAGE_BY_CODE[code]


class AppError(Exception):
    """Base class for expected, client-safe failures raised by application services.

    `message`, `details` and `headers` are returned to the client, so they must never
    contain secrets or internal diagnostics.
    """

    def __init__(
        self,
        code: ErrorCode,
        *,
        status_code: int,
        message: str | None = None,
        details: Sequence[ErrorDetail] = (),
        headers: Mapping[str, str] | None = None,
    ) -> None:
        self.code = code
        self.status_code = status_code
        self.message = message or default_message(code)
        self.details = tuple(details)
        self.headers = dict(headers) if headers else None
        super().__init__(self.message)


async def handle_app_error(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, AppError):  # registered for AppError only
        raise exc
    return error_response(
        request,
        status_code=exc.status_code,
        code=exc.code,
        message=exc.message,
        details=exc.details,
        headers=exc.headers,
    )


async def handle_http_exception(request: Request, exc: Exception) -> Response:
    """Framework HTTP errors (unknown route, wrong method, ...).

    `exc.detail` is not echoed: it is free text that may contain internal details.
    Expected domain failures should raise `AppError` with a deliberate message.
    """
    if not isinstance(exc, StarletteHTTPException):  # registered for StarletteHTTPException only
        raise exc
    code = code_for_status(exc.status_code)
    return error_response(
        request,
        status_code=exc.status_code,
        code=code,
        message=default_message(code),
        headers=exc.headers,
    )


def _validation_details(exc: RequestValidationError) -> list[ErrorDetail]:
    # Only location, message and type are returned. The rejected `input` and `ctx`
    # are omitted because they may contain secrets such as passwords or tokens.
    return [
        ErrorDetail(
            field=".".join(str(part) for part in error.get("loc", ())) or None,
            message=str(error.get("msg", "Invalid value.")),
            type=str(error["type"]) if "type" in error else None,
        )
        for error in exc.errors()
    ]


async def handle_validation_error(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, RequestValidationError):  # registered for RequestValidationError only
        raise exc
    return error_response(
        request,
        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        code=ErrorCode.VALIDATION_ERROR,
        message=default_message(ErrorCode.VALIDATION_ERROR),
        details=_validation_details(exc),
    )


async def handle_unexpected_error(request: Request, exc: Exception) -> Response:
    """Last-resort handler: log server-side, return a generic body to the client."""
    request_id = request_id_for(request)
    logger.error(
        "unhandled exception",
        exc_info=exc,
        extra={
            "request_id": request_id,
            "http_method": request.method,
            "http_path": request.url.path,
            "exception_type": type(exc).__name__,
        },
    )
    return error_response(
        request,
        status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
        code=ErrorCode.INTERNAL_ERROR,
        message=default_message(ErrorCode.INTERNAL_ERROR),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_exception)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
