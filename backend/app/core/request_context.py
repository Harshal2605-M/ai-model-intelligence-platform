"""Request ID parsing, generation and context propagation."""

import re
import uuid
from contextvars import ContextVar, Token

from starlette.requests import Request

REQUEST_ID_HEADER = "X-Request-ID"

# Canonical 8-4-4-4-12 hexadecimal form only. Braced, URN and unhyphenated
# variants are treated as malformed so the echoed value is always canonical.
_CANONICAL_UUID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_CANONICAL_UUID_LENGTH = 36

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def parse_request_id(raw: str | None) -> str | None:
    """Return the normalized (lower-case) UUID if `raw` is a canonical UUID, else None."""
    if raw is None or len(raw) != _CANONICAL_UUID_LENGTH or not _CANONICAL_UUID.fullmatch(raw):
        return None
    return str(uuid.UUID(raw))


def new_request_id() -> str:
    return str(uuid.uuid4())


def resolve_request_id(raw: str | None) -> str:
    """Preserve a valid incoming request ID; replace a missing or malformed one."""
    return parse_request_id(raw) or new_request_id()


def get_request_id() -> str | None:
    """Request ID bound to the current execution context, if any."""
    return _request_id.get()


def bind_request_id(request_id: str) -> Token[str | None]:
    return _request_id.set(request_id)


def unbind_request_id(token: Token[str | None]) -> None:
    _request_id.reset(token)


def request_id_for(request: Request) -> str:
    """Request ID assigned to `request` by the middleware.

    Falls back to the context variable and finally to a fresh ID so that error
    responses always carry an identifier, even outside the middleware.
    """
    assigned = getattr(request.state, "request_id", None)
    if isinstance(assigned, str):
        return assigned
    return get_request_id() or new_request_id()
