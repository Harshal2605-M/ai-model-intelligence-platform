"""Password hashing, opaque tokens and access tokens (app/core/security.py)."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import argon2
import jwt
import pytest

from app.core.security import (
    ACCESS_TOKEN_AUDIENCE,
    ACCESS_TOKEN_ISSUER,
    InvalidAccessTokenError,
    PasswordHasher,
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_opaque_token,
)
from tests.helpers import TEST_SECRET_KEY, cheap_password_hasher

PASSWORD = "correct horse battery staple"
USER_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
SESSION_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")


# Passwords -----------------------------------------------------------------


def test_default_hasher_produces_argon2id_hashes() -> None:
    password_hash = PasswordHasher().hash(PASSWORD)

    assert password_hash.startswith("$argon2id$")
    assert PASSWORD not in password_hash


def test_hasher_refuses_non_argon2id_configuration() -> None:
    with pytest.raises(ValueError, match="Argon2id"):
        PasswordHasher(argon2.PasswordHasher(type=argon2.Type.I))


def test_verify_accepts_only_the_original_password() -> None:
    hasher = cheap_password_hasher()
    password_hash = hasher.hash(PASSWORD)

    assert hasher.verify(password_hash, PASSWORD) is True
    assert hasher.verify(password_hash, PASSWORD + "x") is False


def test_verify_returns_false_for_a_malformed_hash() -> None:
    assert cheap_password_hasher().verify("not-a-hash", PASSWORD) is False


def test_same_password_hashes_differently_each_time() -> None:
    hasher = cheap_password_hasher()

    assert hasher.hash(PASSWORD) != hasher.hash(PASSWORD)


def test_needs_rehash_when_parameters_change() -> None:
    old_hash = cheap_password_hasher().hash(PASSWORD)

    assert cheap_password_hasher().needs_rehash(old_hash) is False
    assert PasswordHasher().needs_rehash(old_hash) is True


def test_verify_dummy_does_not_raise() -> None:
    cheap_password_hasher().verify_dummy(PASSWORD)


# Opaque tokens --------------------------------------------------------------


def test_opaque_tokens_are_random_and_url_safe() -> None:
    tokens = {generate_opaque_token() for _ in range(100)}

    assert len(tokens) == 100
    assert all(len(token) >= 43 for token in tokens)  # 32 bytes, base64url
    assert all(token.replace("-", "").replace("_", "").isalnum() for token in tokens)


def test_opaque_token_hash_is_sha256_hex_and_not_the_token() -> None:
    token = generate_opaque_token()

    digest = hash_opaque_token(token)

    assert digest == hashlib.sha256(token.encode()).hexdigest()
    assert len(digest) == 64
    assert token not in digest


# Access tokens --------------------------------------------------------------


def _token(**overrides: object) -> str:
    values: dict[str, object] = {
        "secret_key": TEST_SECRET_KEY,
        "user_id": USER_ID,
        "session_id": SESSION_ID,
        "issued_at": datetime.now(UTC),
        "lifetime": timedelta(minutes=30),
    }
    values.update(overrides)
    return create_access_token(**values)  # type: ignore[arg-type]


def test_access_token_round_trip() -> None:
    claims = decode_access_token(_token(), secret_key=TEST_SECRET_KEY)

    assert claims.user_id == USER_ID
    assert claims.session_id == SESSION_ID


def test_access_token_contains_no_personal_data() -> None:
    payload = jwt.decode(_token(), options={"verify_signature": False})

    assert set(payload) == {"iss", "aud", "sub", "sid", "typ", "iat", "exp", "jti"}


def test_expired_access_token_is_rejected() -> None:
    expired = _token(issued_at=datetime.now(UTC) - timedelta(hours=1))

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(expired, secret_key=TEST_SECRET_KEY)


def test_access_token_signed_with_another_key_is_rejected() -> None:
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(_token(), secret_key="another-secret-key-0123456789abcdefghij")


def test_signing_key_is_derived_not_the_raw_secret() -> None:
    # A token signed directly with SECRET_KEY must not be accepted.
    now = datetime.now(UTC)
    forged = jwt.encode(
        {
            "iss": ACCESS_TOKEN_ISSUER,
            "aud": ACCESS_TOKEN_AUDIENCE,
            "sub": str(USER_ID),
            "sid": str(SESSION_ID),
            "typ": "access",
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "jti": "x",
        },
        TEST_SECRET_KEY,
        algorithm="HS256",
    )

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(forged, secret_key=TEST_SECRET_KEY)


def test_unsigned_alg_none_token_is_rejected() -> None:
    payload = _token().split(".")[1]
    none_header = "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0"  # {"alg":"none","typ":"JWT"}

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(f"{none_header}.{payload}.", secret_key=TEST_SECRET_KEY)


def test_tampered_payload_is_rejected() -> None:
    header, _, signature = _token().split(".")
    other_payload = _token(user_id=uuid.uuid4()).split(".")[1]

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(f"{header}.{other_payload}.{signature}", secret_key=TEST_SECRET_KEY)


@pytest.mark.parametrize("token", ["", "garbage", "a.b.c", "x" * 5000])
def test_malformed_access_tokens_are_rejected(token: str) -> None:
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(token, secret_key=TEST_SECRET_KEY)
