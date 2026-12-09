"""Disposable PostgreSQL and Redis containers for integration tests (Testcontainers).

Without a reachable Docker daemon these tests are skipped with a reason. Set
REQUIRE_INTEGRATION_TESTS=1 (as CI should) to make a missing Docker a failure,
so the integration gate can never be skipped silently.
"""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine

from app.config import Settings
from app.infrastructure.database import create_db_engine
from tests.helpers import make_settings

POSTGRES_IMAGE = "postgres:17"  # same major versions as docker-compose.yml
REDIS_IMAGE = "redis:7-alpine"


def _docker_unavailable_reason() -> str | None:
    try:
        import docker

        docker.from_env().ping()
    except Exception as exc:
        return f"Docker is not available ({type(exc).__name__})"
    return None


@pytest.fixture(scope="session")
def _docker() -> None:
    reason = _docker_unavailable_reason()
    if reason is None:
        return
    if os.environ.get("REQUIRE_INTEGRATION_TESTS") == "1":
        pytest.fail(f"{reason}; integration tests are required")
    pytest.skip(reason)


@pytest.fixture(scope="session")
def postgres_url(_docker: None) -> Iterator[str]:
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer(POSTGRES_IMAGE, driver="psycopg") as container:
        yield container.get_connection_url()


@pytest.fixture(scope="session")
def redis_url(_docker: None) -> Iterator[str]:
    from testcontainers.community.redis import RedisContainer

    with RedisContainer(REDIS_IMAGE) as container:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(6379)
        yield f"redis://{host}:{port}/0"


@pytest.fixture
def integration_settings(postgres_url: str, redis_url: str) -> Settings:
    return make_settings(database_url=postgres_url, redis_url=redis_url)


@pytest.fixture
def engine(integration_settings: Settings) -> Iterator[Engine]:
    db_engine = create_db_engine(integration_settings)
    yield db_engine
    db_engine.dispose()
