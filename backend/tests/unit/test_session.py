"""Session lifecycle guarantees, verified with a recording fake session."""

from types import SimpleNamespace
from typing import Any, cast

import pytest
from sqlalchemy.engine import make_url

from app.infrastructure.database import (
    SessionFactory,
    create_db_engine,
    create_session_factory,
    get_db_session,
    session_scope,
)
from tests.helpers import make_settings


class _RecordingSession:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def commit(self) -> None:
        self.calls.append("commit")

    def rollback(self) -> None:
        self.calls.append("rollback")

    def close(self) -> None:
        self.calls.append("close")


class _BoomError(Exception):
    pass


def _factory() -> tuple[SessionFactory, _RecordingSession]:
    session = _RecordingSession()
    return cast(SessionFactory, lambda: session), session


def _request_with(factory: SessionFactory) -> Any:
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(session_factory=factory)))


def test_session_scope_commits_then_closes_on_success() -> None:
    factory, session = _factory()

    with session_scope(factory) as yielded:
        assert yielded is session

    assert session.calls == ["commit", "close"]


def test_session_scope_rolls_back_and_reraises_on_error() -> None:
    factory, session = _factory()

    with pytest.raises(_BoomError), session_scope(factory):
        raise _BoomError

    assert session.calls == ["rollback", "close"]


def test_request_session_closes_without_committing() -> None:
    factory, session = _factory()
    dependency = get_db_session(_request_with(factory))

    assert next(dependency) is session
    with pytest.raises(StopIteration):
        next(dependency)

    assert session.calls == ["close"]


def test_request_session_rolls_back_when_the_request_fails() -> None:
    factory, session = _factory()
    dependency = get_db_session(_request_with(factory))
    next(dependency)

    with pytest.raises(_BoomError):
        dependency.throw(_BoomError())

    assert session.calls == ["rollback", "close"]


def test_engine_uses_settings_and_psycopg_without_connecting() -> None:
    settings = make_settings(database_pool_size=3, database_max_overflow=4)

    engine = create_db_engine(settings)
    try:
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.dialect.driver == "psycopg"
        assert engine.pool.size() == 3  # type: ignore[attr-defined]
        assert engine.pool._max_overflow == 4  # type: ignore[attr-defined]
        assert engine.pool._pre_ping is True
        # The rendered URL masks the password.
        assert "unreachable-db-password" not in repr(engine)
        assert engine.url == make_url(settings.database_url.get_secret_value())
    finally:
        engine.dispose()


def test_session_factory_keeps_objects_readable_after_commit() -> None:
    engine = create_db_engine(make_settings())
    try:
        factory = create_session_factory(engine)
        assert factory.kw["expire_on_commit"] is False
        assert factory.kw["bind"] is engine
    finally:
        engine.dispose()
