"""Engine, session and convention behaviour against a real PostgreSQL."""

import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, MetaData, String, func, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import Settings
from app.infrastructure.database import (
    NAMING_CONVENTION,
    Base,
    DbSession,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    create_session_factory,
    database_is_available,
    session_scope,
)
from app.main import close_app_resources, create_app
from tests.helpers import api_client

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class _ProbeBase(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = Base.type_annotation_map


class _Note(UUIDPrimaryKeyMixin, TimestampMixin, _ProbeBase):
    __tablename__ = "t2_probe_notes"

    body: Mapped[str] = mapped_column(String(100))


@pytest.fixture
def notes_table(engine: Engine) -> Iterator[None]:
    _ProbeBase.metadata.create_all(engine)
    yield
    _ProbeBase.metadata.drop_all(engine)


def _count_notes(engine: Engine, body: str) -> int:
    with engine.connect() as connection:
        return int(
            connection.execute(
                text("SELECT count(*) FROM t2_probe_notes WHERE body = :body"), {"body": body}
            ).scalar_one()
        )


def test_engine_connects_with_utc_and_application_name(engine: Engine) -> None:
    with engine.connect() as connection:
        assert connection.execute(text("SELECT 1")).scalar_one() == 1
        assert connection.execute(text("SHOW timezone")).scalar_one() == "UTC"
        application_name = connection.execute(text("SHOW application_name")).scalar_one()
        assert application_name == "ai-model-api"
    assert database_is_available(engine) is True


@pytest.mark.usefixtures("notes_table")
def test_session_scope_commits_on_success(engine: Engine) -> None:
    with session_scope(create_session_factory(engine)) as session:
        session.add(_Note(body="committed"))

    assert _count_notes(engine, "committed") == 1


@pytest.mark.usefixtures("notes_table")
def test_session_scope_rolls_back_on_error(engine: Engine) -> None:
    def write_then_fail() -> None:
        with session_scope(create_session_factory(engine)) as session:
            session.add(_Note(body="rolled-back"))
            session.flush()  # the INSERT reaches PostgreSQL inside the transaction
            raise RuntimeError("abort")

    with pytest.raises(RuntimeError, match="abort"):
        write_then_fail()

    assert _count_notes(engine, "rolled-back") == 0


@pytest.mark.usefixtures("notes_table")
def test_mixins_generate_ids_and_utc_timestamps(engine: Engine) -> None:
    factory = create_session_factory(engine)
    with session_scope(factory) as session:
        note = _Note(body="timestamps")
        session.add(note)
        session.flush()
        created_id = note.id

    with session_scope(factory) as session:
        stored = session.get(_Note, created_id)
        assert stored is not None
        assert isinstance(stored.id, uuid.UUID)
        assert stored.created_at.utcoffset() == UTC.utcoffset(None)
        assert abs((datetime.now(UTC) - stored.created_at).total_seconds()) < 60
        first_updated_at = stored.updated_at

    time.sleep(0.01)  # now() is per-transaction; use a later transaction
    with session_scope(factory) as session:
        stored = session.get(_Note, created_id)
        assert stored is not None
        stored.body = "timestamps-updated"

    with session_scope(factory) as session:
        stored = session.get(_Note, created_id)
        assert stored is not None
        assert stored.updated_at > first_updated_at

    # Raw SQL inserts also get a UUID from the server-side default.
    with engine.begin() as connection:
        raw_id = connection.execute(
            text("INSERT INTO t2_probe_notes (body) VALUES ('raw') RETURNING id")
        ).scalar_one()
    assert isinstance(raw_id, uuid.UUID)


@pytest.mark.usefixtures("notes_table")
async def test_request_session_rolls_back_uncommitted_work(
    integration_settings: Settings, engine: Engine
) -> None:
    app = create_app(integration_settings)

    @app.post("/api/v1/_test/notes/{body}")
    def create_note(body: str, session: DbSession, commit: bool = False) -> dict[str, int]:
        session.add(_Note(body=body))
        session.flush()
        if commit:
            session.commit()
        elif body == "fail":
            raise RuntimeError("request failed after writing")
        return {"count": session.scalar(select(func.count()).select_from(_Note)) or 0}

    try:
        async with api_client(app) as client:
            assert (await client.post("/api/v1/_test/notes/kept?commit=true")).status_code == 200
            assert (await client.post("/api/v1/_test/notes/uncommitted")).status_code == 200
            assert (await client.post("/api/v1/_test/notes/fail")).status_code == 500
        # Every pooled connection was returned, including after the failure.
        assert app.state.db_engine.pool.checkedout() == 0
    finally:
        close_app_resources(app)

    assert _count_notes(engine, "kept") == 1
    # Without an explicit commit the work is discarded when the session closes.
    assert _count_notes(engine, "uncommitted") == 0
    assert _count_notes(engine, "fail") == 0
