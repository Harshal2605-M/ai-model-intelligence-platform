import pytest
from pydantic import ValidationError

from tests.helpers import UNREACHABLE_DB_PASSWORD, make_settings

SECRET_PASSWORD = "Sup3r-Secret-Pw"


def test_database_and_redis_urls_are_masked() -> None:
    settings = make_settings(
        database_url=f"postgresql+psycopg://app:{SECRET_PASSWORD}@db.internal:5432/app",
        redis_url=f"redis://:{SECRET_PASSWORD}@cache.internal:6379/0",
    )

    assert SECRET_PASSWORD not in repr(settings)
    assert SECRET_PASSWORD not in str(settings.model_dump())
    assert UNREACHABLE_DB_PASSWORD not in repr(make_settings())


def test_database_url_is_required() -> None:
    with pytest.raises(ValidationError, match="database_url"):
        make_settings(database_url=None)


def test_redis_url_is_required() -> None:
    with pytest.raises(ValidationError, match="redis_url"):
        make_settings(redis_url=None)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (f"postgresql://app:{SECRET_PASSWORD}@db:5432/app", "postgresql\\+psycopg:// driver"),
        (f"postgresql+psycopg2://app:{SECRET_PASSWORD}@db/app", "postgresql\\+psycopg:// driver"),
        ("sqlite:///local.db", "postgresql\\+psycopg:// driver"),
        (f"postgresql+psycopg://app:{SECRET_PASSWORD}@db:5432/", "host and a database name"),
        (f"postgresql+psycopg://app:{SECRET_PASSWORD}@/app", "host and a database name"),
        (f"not a url {SECRET_PASSWORD}", "not a valid database URL"),
    ],
)
def test_invalid_database_url_is_rejected_without_echoing_it(url: str, expected: str) -> None:
    with pytest.raises(ValidationError, match=expected) as exc_info:
        make_settings(database_url=url)

    assert SECRET_PASSWORD not in str(exc_info.value)


@pytest.mark.parametrize("url", ["http://cache:6379", "cache:6379", "", "unix:///tmp/redis.sock"])
def test_invalid_redis_url_is_rejected(url: str) -> None:
    with pytest.raises(ValidationError, match="REDIS_URL must start with"):
        make_settings(redis_url=url)


def test_tls_redis_url_is_accepted() -> None:
    settings = make_settings(redis_url="rediss://cache.internal:6380/0")

    assert settings.redis_url.get_secret_value().startswith("rediss://")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("database_pool_size", 0),
        ("database_max_overflow", -1),
        ("database_pool_timeout_seconds", 0),
        ("database_connect_timeout_seconds", 0),
        ("redis_timeout_seconds", 0),
    ],
)
def test_pool_and_timeout_bounds(field: str, value: float) -> None:
    with pytest.raises(ValidationError, match=field):
        make_settings(**{field: value})
