import uuid

import pytest

from app.core.request_context import (
    bind_request_id,
    get_request_id,
    parse_request_id,
    resolve_request_id,
    unbind_request_id,
)

VALID = "3f2b8c1e-4a5d-4e6f-9a7b-1c2d3e4f5a6b"


def test_parse_accepts_canonical_uuid() -> None:
    assert parse_request_id(VALID) == VALID


def test_parse_normalizes_upper_case() -> None:
    assert parse_request_id(VALID.upper()) == VALID


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "not-a-uuid",
        VALID.replace("-", ""),
        "{" + VALID + "}",
        "urn:uuid:" + VALID,
        VALID + "\n",
        VALID + " ",
        VALID[:-1] + "g",
        VALID + "0" * 1000,
        "../../etc/passwd",
    ],
)
def test_parse_rejects_malformed_values(raw: str | None) -> None:
    assert parse_request_id(raw) is None


def test_resolve_preserves_valid_and_generates_otherwise() -> None:
    assert resolve_request_id(VALID) == VALID

    generated = resolve_request_id("malformed")

    assert uuid.UUID(generated).version == 4
    assert generated != resolve_request_id(None)


def test_bind_and_unbind_request_id() -> None:
    assert get_request_id() is None
    token = bind_request_id(VALID)
    assert get_request_id() == VALID
    unbind_request_id(token)
    assert get_request_id() is None
