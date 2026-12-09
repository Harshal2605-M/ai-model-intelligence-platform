"""Redaction of credentials and secrets from log output and diagnostic payloads."""

import re
from collections.abc import Mapping
from typing import Any

REDACTED = "[REDACTED]"

_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")

# Matched against a normalized key (snake_case, lower-case) on segment boundaries so
# that e.g. `access_token`, `x-api-key` and `Set-Cookie` match, but `max_output_tokens`
# or `author` do not.
_SENSITIVE_KEY = re.compile(
    r"(?:^|_)(?:"
    r"password|passwd|pwd|passphrase|secret|token|authorization|auth|cookie|set_cookie"
    r"|credentials?|api_?key|private_?key|secret_?key|session_?id|signature|dsn"
    r")(?:$|_)"
)

_AUTH_SCHEME_VALUE = re.compile(r"(?i)\b(bearer|basic|token)\s+[A-Za-z0-9\-._~+/]+=*")
_JWT_LIKE = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*")
_KEY_VALUE = re.compile(
    r"(?i)\b([\w-]*(?:password|passwd|secret|token|api[_-]?key|authorization|cookie|credential)"
    r"[\w-]*)"
    r"(\"?'?\s*[:=]\s*\"?'?)"
    r"(?!\[REDACTED\])([^\s\"'&,;]+)"
)


def is_sensitive_key(key: str) -> bool:
    """Return True if a mapping key or header name names a credential or secret."""
    normalized = _CAMEL_BOUNDARY.sub("_", key).lower().replace("-", "_").replace(" ", "_")
    return _SENSITIVE_KEY.search(normalized) is not None


def redact_text(text: str) -> str:
    """Mask credential-looking substrings in free text (messages, tracebacks)."""
    text = _AUTH_SCHEME_VALUE.sub(lambda m: f"{m.group(1)} {REDACTED}", text)
    text = _JWT_LIKE.sub(REDACTED, text)
    return _KEY_VALUE.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)


def redact_value(value: Any) -> Any:
    """Recursively redact sensitive keys in mappings and credential-looking text."""
    if isinstance(value, Mapping):
        return {
            str(key): REDACTED if is_sensitive_key(str(key)) else redact_value(item)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value
