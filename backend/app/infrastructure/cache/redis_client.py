"""Redis client creation and readiness probe."""

import logging

from redis import Redis
from redis.exceptions import RedisError

from app.config import Settings

logger = logging.getLogger("app.redis")


def create_redis_client(settings: Settings) -> Redis:
    """Create a pooled client. No connection is opened until the first command."""
    return Redis.from_url(
        settings.redis_url.get_secret_value(),
        socket_connect_timeout=settings.redis_timeout_seconds,
        socket_timeout=settings.redis_timeout_seconds,
        health_check_interval=30,
    )


def redis_is_available(client: Redis) -> bool:
    """Readiness probe: does Redis answer PING?"""
    try:
        return bool(client.ping())
    except (RedisError, OSError) as exc:
        logger.warning(
            "redis readiness check failed",
            extra={"dependency": "redis", "exception_type": type(exc).__name__},
        )
        return False
