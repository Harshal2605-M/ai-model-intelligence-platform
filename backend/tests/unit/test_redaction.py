import pytest

from app.core.redaction import REDACTED, is_sensitive_key, redact_text, redact_value

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJlLXZhbHVl"


@pytest.mark.parametrize(
    "key",
    [
        "Authorization",
        "authorization",
        "Proxy-Authorization",
        "Cookie",
        "Set-Cookie",
        "password",
        "new_password",
        "SECRET_KEY",
        "client_secret",
        "access_token",
        "refreshToken",
        "token",
        "X-API-Key",
        "api_key",
        "apiKey",
        "private_key",
        "credentials",
        "session_id",
    ],
)
def test_sensitive_keys(key: str) -> None:
    assert is_sensitive_key(key) is True


@pytest.mark.parametrize(
    "key",
    [
        "max_output_tokens",
        "input_tokens",
        "author",
        "status",
        "test_case_key",
        "path",
        "request_id",
    ],
)
def test_non_sensitive_keys(key: str) -> None:
    assert is_sensitive_key(key) is False


def test_redact_value_masks_nested_sensitive_keys() -> None:
    payload = {
        "user": "alice",
        "headers": {"Authorization": "Bearer abc123", "Accept": "application/json"},
        "items": [{"api_key": "sk-live-1"}, {"name": "ok"}],
        "max_output_tokens": 512,
    }

    assert redact_value(payload) == {
        "user": "alice",
        "headers": {"Authorization": REDACTED, "Accept": "application/json"},
        "items": [{"api_key": REDACTED}, {"name": "ok"}],
        "max_output_tokens": 512,
    }


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("Authorization: Bearer abc.def-123", "abc.def-123"),
        ("using basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
        (f"token {JWT}", JWT),
        (f"decoded {JWT} from header", JWT),
        ("password=hunter2", "hunter2"),
        ("db_password: 's3cr3t!'", "s3cr3t!"),
        ("GET /callback?code=1&access_token=tok_live_999&x=1", "tok_live_999"),
        ('{"client_secret": "shh-very-secret"}', "shh-very-secret"),
        ("api-key=sk_test_42", "sk_test_42"),
    ],
)
def test_redact_text_masks_credentials(text: str, secret: str) -> None:
    redacted = redact_text(text)

    assert secret not in redacted
    assert REDACTED in redacted


def test_redact_text_leaves_ordinary_text_unchanged() -> None:
    text = "request completed for /api/v1/health/live in 3.2 ms"

    assert redact_text(text) == text
