"""Security primitives: password hashing, opaque tokens and access tokens.

Nothing here touches the database or HTTP; the identity module composes these.
Raw passwords and tokens are never logged or persisted by this module.
"""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import argon2
import jwt
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# Password policy (DECISIONS.md T3-D8): length only, no composition rules.
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128

# S105: public JWT parameters, not secrets.
ACCESS_TOKEN_ALGORITHM = "HS256"  # noqa: S105
ACCESS_TOKEN_ISSUER = "ai-model-intelligence-api"  # noqa: S105
ACCESS_TOKEN_AUDIENCE = "ai-model-intelligence-api"  # noqa: S105
ACCESS_TOKEN_TYPE = "access"  # noqa: S105
# Tolerated clock difference when checking `exp`/`iat`.
ACCESS_TOKEN_LEEWAY_SECONDS = 10
# Anything longer is not a token we issued; reject before parsing.
MAX_ACCESS_TOKEN_LENGTH = 2048
_REQUIRED_CLAIMS = ("iss", "aud", "sub", "sid", "typ", "iat", "exp", "jti")

# Domain separation: the JWT signing key is derived from SECRET_KEY rather than
# being SECRET_KEY itself, so other uses of SECRET_KEY cannot produce valid tokens.
_ACCESS_TOKEN_KEY_LABEL = b"ai-model-intelligence/access-token-signing/v1"

OPAQUE_TOKEN_BYTES = 32


class PasswordHasher:
    """Argon2id hashing with a constant-cost path for unknown accounts."""

    def __init__(self, hasher: argon2.PasswordHasher | None = None) -> None:
        # argon2-cffi defaults follow RFC 9106's recommended Argon2id profile.
        self._hasher = hasher or argon2.PasswordHasher(type=argon2.Type.ID)
        if self._hasher.type is not argon2.Type.ID:
            raise ValueError("Password hashing must use Argon2id")
        self._dummy_hash: str | None = None

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        """Return True only for a matching password; never raises for bad input."""
        try:
            return self._hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        """True when the stored hash uses parameters other than the current ones."""
        try:
            return self._hasher.check_needs_rehash(password_hash)
        except InvalidHashError:
            return True

    def verify_dummy(self, password: str) -> None:
        """Spend the same work as a real verification when no account exists.

        Without this, a login for an unknown email returns measurably faster than
        one with a wrong password, revealing which emails are registered.
        """
        if self._dummy_hash is None:
            self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(16))
        self.verify(self._dummy_hash, password)


def generate_opaque_token() -> str:
    """URL-safe random token for refresh sessions and email verification."""
    return secrets.token_urlsafe(OPAQUE_TOKEN_BYTES)


def hash_opaque_token(token: str) -> str:
    """SHA-256 hex digest stored in place of the raw token.

    A fast hash is appropriate here (unlike passwords): the token carries 256 bits
    of randomness, so it cannot be brute-forced from its digest.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class InvalidAccessTokenError(Exception):
    """The access token is missing claims, expired, tampered with or malformed."""


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    session_id: uuid.UUID


def _signing_key(secret_key: str) -> bytes:
    return hmac.new(secret_key.encode("utf-8"), _ACCESS_TOKEN_KEY_LABEL, hashlib.sha256).digest()


def create_access_token(
    *,
    secret_key: str,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    issued_at: datetime,
    lifetime: timedelta,
) -> str:
    """Sign a short-lived access token bound to a refresh session (`sid`)."""
    payload = {
        "iss": ACCESS_TOKEN_ISSUER,
        "aud": ACCESS_TOKEN_AUDIENCE,
        "sub": str(user_id),
        "sid": str(session_id),
        "typ": ACCESS_TOKEN_TYPE,
        "iat": issued_at,
        "exp": issued_at + lifetime,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, _signing_key(secret_key), algorithm=ACCESS_TOKEN_ALGORITHM)


def decode_access_token(token: str, *, secret_key: str) -> AccessTokenClaims:
    """Verify signature, issuer, audience, expiry and type; return the claims."""
    if len(token) > MAX_ACCESS_TOKEN_LENGTH:
        raise InvalidAccessTokenError
    try:
        payload = jwt.decode(
            token,
            _signing_key(secret_key),
            # An explicit allow-list prevents algorithm-confusion attacks ("none", RS/HS swap).
            algorithms=[ACCESS_TOKEN_ALGORITHM],
            audience=ACCESS_TOKEN_AUDIENCE,
            issuer=ACCESS_TOKEN_ISSUER,
            leeway=ACCESS_TOKEN_LEEWAY_SECONDS,
            options={"require": list(_REQUIRED_CLAIMS)},
        )
    except jwt.PyJWTError:
        raise InvalidAccessTokenError from None
    if payload.get("typ") != ACCESS_TOKEN_TYPE:
        raise InvalidAccessTokenError
    try:
        return AccessTokenClaims(
            user_id=uuid.UUID(str(payload["sub"])),
            session_id=uuid.UUID(str(payload["sid"])),
        )
    except ValueError:
        raise InvalidAccessTokenError from None
