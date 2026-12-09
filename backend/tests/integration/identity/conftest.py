"""Identity integration fixtures: a migrated database, real Redis and the app.

The database is created once per session and upgraded with the real migrations
(so seeds and constraints are exactly what production gets). Each test starts
from empty identity tables, the seeded roles, and an empty Redis.
"""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from redis import Redis
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import Settings
from app.infrastructure.email import InMemoryEmailSender
from app.main import close_app_resources, create_app
from tests.helpers import api_client, cheap_password_hasher, make_settings

BACKEND_DIR = Path(__file__).resolve().parents[3]
IDENTITY_DB = "t3_identity"
# Everything except the seeded platform_roles.
IDENTITY_TABLES = (
    "audit_events, email_verification_tokens, refresh_sessions, user_platform_roles, users"
)


@pytest.fixture(scope="session")
def identity_database_url(postgres_url: str) -> Iterator[str]:
    admin = create_engine(postgres_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{IDENTITY_DB}"'))
        connection.execute(text(f'CREATE DATABASE "{IDENTITY_DB}"'))
    url = make_url(postgres_url).set(database=IDENTITY_DB).render_as_string(hide_password=False)

    engine = create_engine(url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    engine.dispose()
    try:
        yield url
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{IDENTITY_DB}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def identity_engine(identity_database_url: str) -> Iterator[Engine]:
    engine = create_engine(identity_database_url)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_identity_state(identity_engine: Engine, redis_url: str) -> None:
    """Reset identity tables and Redis before each test.

    `audit_events` has triggers that reject TRUNCATE (migration c3d1f7a92b10). This
    cleanup bypasses them explicitly and narrowly: `SET LOCAL` puts only this one
    transaction in replica mode, where ordinary triggers do not fire, and the
    setting ends with the transaction. It needs the superuser that Testcontainers
    provides. The application's own connections never change this setting, and
    `test_audit_integrity.py` checks the triggers are active after this cleanup.
    """
    with identity_engine.begin() as connection:
        connection.execute(text("SET LOCAL session_replication_role = replica"))
        connection.execute(text(f"TRUNCATE {IDENTITY_TABLES}"))
    with Redis.from_url(redis_url) as redis:
        redis.flushdb()


@pytest.fixture
def db(identity_engine: Engine) -> Iterator[Session]:
    """A separate session for asserting on (and arranging) database state."""
    with Session(identity_engine) as session:
        yield session


@pytest.fixture
def identity_settings(identity_database_url: str, redis_url: str) -> Settings:
    return make_settings(database_url=identity_database_url, redis_url=redis_url)


@pytest.fixture
def outbox() -> InMemoryEmailSender:
    return InMemoryEmailSender()


def build_identity_app(settings: Settings, outbox: InMemoryEmailSender | None) -> FastAPI:
    app = create_app(settings)
    app.state.email_sender = outbox
    app.state.password_hasher = cheap_password_hasher()
    return app


@pytest.fixture
def identity_app(identity_settings: Settings, outbox: InMemoryEmailSender) -> Iterator[FastAPI]:
    app = build_identity_app(identity_settings, outbox)
    yield app
    close_app_resources(app)


@pytest.fixture
async def client(identity_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with api_client(identity_app) as test_client:
        yield test_client
