"""Engine and session lifecycle (synchronous SQLAlchemy 2.0 + psycopg 3).

Transaction ownership: application services decide when to `commit()`. The
helpers here guarantee the other half: any error rolls the transaction back and
the session is always closed, returning its connection to the pool.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings

logger = logging.getLogger("app.database")

SessionFactory = sessionmaker[Session]


def create_db_engine(settings: Settings, *, application_name: str = "ai-model-api") -> Engine:
    """Create the process-wide connection pool. No connection is opened until first use."""
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=settings.database_pool_timeout_seconds,
        # Detect connections dropped by PostgreSQL restarts or idle timeouts
        # before handing them to a request.
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": settings.database_connect_timeout_seconds,
            # Store and return timestamps in UTC regardless of server defaults.
            "options": "-c timezone=UTC",
            "application_name": application_name,
        },
    )


def create_session_factory(engine: Engine) -> SessionFactory:
    # expire_on_commit=False: objects stay readable after commit (e.g. when
    # building the response) without triggering a surprise lazy reload.
    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope(factory: SessionFactory) -> Iterator[Session]:
    """Unit of work for scripts and workers: commit on success, roll back on error."""
    session = factory()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


def get_db_session(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one session per request.

    Does not commit. Services commit explicitly, so a commit failure surfaces as
    an error response instead of happening after a success response was sent.
    Uncommitted work is rolled back when the session closes.
    """
    factory: SessionFactory = request.app.state.session_factory
    session = factory()
    try:
        yield session
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


DbSession = Annotated[Session, Depends(get_db_session)]


def database_is_available(engine: Engine) -> bool:
    """Readiness probe: can a pooled connection run a trivial query?"""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        # Type only: driver messages can include host, port and user names.
        logger.warning(
            "database readiness check failed",
            extra={"dependency": "database", "exception_type": type(exc).__name__},
        )
        return False
    return True
