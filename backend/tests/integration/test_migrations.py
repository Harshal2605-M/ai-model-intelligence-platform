"""Alembic upgrade/downgrade against a dedicated, disposable PostgreSQL database."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.engine import make_url

import app.model_registry  # noqa: F401 - the drift check must see every model
from app.infrastructure.database import Base

pytestmark = pytest.mark.integration

BACKEND_DIR = Path(__file__).resolve().parents[2]
MIGRATION_DB = "t2_migration_check"


@pytest.fixture
def migration_engine(postgres_url: str) -> Iterator[Engine]:
    """A separate database, so tables created by other tests cannot cause drift."""
    admin = create_engine(postgres_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{MIGRATION_DB}"'))
        connection.execute(text(f'CREATE DATABASE "{MIGRATION_DB}"'))
    engine = create_engine(make_url(postgres_url).set(database=MIGRATION_DB))
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{MIGRATION_DB}"'))
        admin.dispose()


def _alembic_config() -> Config:
    return Config(str(BACKEND_DIR / "alembic.ini"))


def _run(engine: Engine, action: str, revision: str) -> None:
    config = _alembic_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        getattr(command, action)(config, revision)


def _current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def test_single_linear_history_with_a_head() -> None:
    script = ScriptDirectory.from_config(_alembic_config())

    assert len(script.get_heads()) == 1
    assert script.get_current_head() is not None


def test_upgrade_downgrade_upgrade_cycle(migration_engine: Engine) -> None:
    head = ScriptDirectory.from_config(_alembic_config()).get_current_head()

    _run(migration_engine, "upgrade", "head")
    assert _current_revision(migration_engine) == head
    assert "alembic_version" in inspect(migration_engine).get_table_names()

    _run(migration_engine, "downgrade", "base")
    assert _current_revision(migration_engine) is None

    _run(migration_engine, "upgrade", "head")
    assert _current_revision(migration_engine) == head


def test_models_and_migrations_have_not_drifted(migration_engine: Engine) -> None:
    """Fails if an ORM model changes without a matching migration (CI gate)."""
    _run(migration_engine, "upgrade", "head")

    with migration_engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"compare_type": True, "compare_server_default": True}
        )
        differences = compare_metadata(context, Base.metadata)

    assert differences == []
