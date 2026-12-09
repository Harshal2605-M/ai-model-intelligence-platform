"""Alembic migration environment.

The database URL comes from the application's validated Settings (DATABASE_URL),
never from alembic.ini. Programmatic callers such as tests may instead pass an
open connection via `config.attributes["connection"]`.
"""

from alembic import context
from sqlalchemy import Connection

from app.config import get_settings
from app.core.logging import configure_logging
from app.infrastructure.database import Base, create_db_engine

# Import ORM model modules here as they are added, so that autogenerate and the
# migration drift test can see their tables, e.g.:
#     import app.modules.identity.models

config = context.config
target_metadata = Base.metadata


def _configure_and_run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_offline() -> None:
    """Emit SQL to stdout (`alembic upgrade head --sql`) without connecting."""
    context.configure(
        url=get_settings().database_url.get_secret_value(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    provided: Connection | None = config.attributes.get("connection")
    if provided is not None:
        _configure_and_run(provided)
        return

    configure_logging(debug=False)
    engine = create_db_engine(get_settings(), application_name="ai-model-migrations")
    try:
        with engine.connect() as connection:
            _configure_and_run(connection)
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
