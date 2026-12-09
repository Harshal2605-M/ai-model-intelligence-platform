"""Fixed-window rate limiting backed by Redis counters (DECISIONS.md T3-D14).

Each (rule, identity) pair gets one Redis key that counts requests in the current
window and expires when the window ends. Keys hold a SHA-256 digest of the
identity, so raw emails and IP addresses are never stored in Redis.
"""

import hashlib
import logging
from dataclasses import dataclass

from redis import Redis
from redis.exceptions import RedisError

from app.core.exceptions import AppError, ErrorCode

logger = logging.getLogger("app.rate_limit")

KEY_PREFIX = "rl"


@dataclass(frozen=True, slots=True)
class RateLimitRule:
    name: str
    limit: int
    window_seconds: int


class RateLimitExceededError(AppError):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            ErrorCode.RATE_LIMITED,
            status_code=429,
            headers={"Retry-After": str(retry_after_seconds)},
        )
        self.retry_after_seconds = retry_after_seconds


class RateLimiterUnavailableError(AppError):
    def __init__(self) -> None:
        super().__init__(ErrorCode.DEPENDENCY_UNAVAILABLE, status_code=503)


def rate_limit_key(rule: RateLimitRule, identity: str) -> str:
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return f"{KEY_PREFIX}:{rule.name}:{digest}"


class RateLimiter:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    def hit(self, rule: RateLimitRule, identity: str) -> None:
        """Count one request; raise if the rule's limit is exceeded in this window.

        Fails closed: if Redis is unreachable the request is refused (503) rather
        than allowed without protection.
        """
        key = rate_limit_key(rule, identity)
        try:
            pipe = self._redis.pipeline(transaction=True)
            pipe.incr(key)
            # NX: set the expiry only if the key has none, so the first request starts
            # the window and later ones do not extend it (Redis >= 7).
            pipe.expire(key, rule.window_seconds, nx=True)
            pipe.ttl(key)
            count, _, ttl = pipe.execute()
        except RedisError as exc:
            logger.warning(
                "rate limiter unavailable",
                extra={"rule": rule.name, "exception_type": type(exc).__name__},
            )
            raise RateLimiterUnavailableError from None
        if int(count) > rule.limit:
            # ttl is -1/-2 only in races with expiry; fall back to the full window.
            retry_after = int(ttl) if int(ttl) > 0 else rule.window_seconds
            raise RateLimitExceededError(retry_after)
