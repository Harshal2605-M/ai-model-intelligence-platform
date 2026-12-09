"""audit_events: database-level append-only protection and transactional writes."""

import uuid

import pytest
from fastapi import FastAPI
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.modules.identity.models import User
from app.modules.reporting.models import AuditEvent
from app.modules.reporting.service import AuditService

pytestmark = pytest.mark.integration


def audit_count(engine: Engine) -> int:
    with engine.connect() as connection:
        return connection.execute(select(func.count()).select_from(AuditEvent)).scalar_one()


@pytest.fixture
def recorded_event(identity_engine: Engine) -> uuid.UUID:
    with Session(identity_engine) as session:
        event = AuditService().record(session, action="test.recorded", resource_type="test")
        session.commit()
        return event.id


# Database-level protection -----------------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_events SET action = 'tampered'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events",
    ],
)
def test_modifying_audit_events_is_rejected_by_the_database(
    identity_engine: Engine, recorded_event: uuid.UUID, statement: str
) -> None:
    with (
        pytest.raises(DBAPIError, match="audit_events is append-only") as raised,
        identity_engine.begin() as connection,
    ):
        connection.execute(text(statement))

    assert raised.value.orig is not None
    assert raised.value.orig.sqlstate == "42501"  # insufficient_privilege
    with identity_engine.connect() as connection:
        action = connection.execute(
            select(AuditEvent.action).where(AuditEvent.id == recorded_event)
        ).scalar_one()
    assert action == "test.recorded"


def test_orm_delete_of_an_audit_event_is_rejected(
    identity_engine: Engine, recorded_event: uuid.UUID
) -> None:
    with Session(identity_engine) as session:
        session.delete(session.get_one(AuditEvent, recorded_event))
        with pytest.raises(DBAPIError, match="append-only"):
            session.commit()

    assert audit_count(identity_engine) == 1


def test_inserting_audit_events_is_still_allowed(identity_engine: Engine) -> None:
    with identity_engine.begin() as connection:
        connection.execute(
            text("INSERT INTO audit_events (action, resource_type) VALUES ('a', 'b')")
        )

    assert audit_count(identity_engine) == 1


def test_application_connections_do_not_bypass_triggers(identity_app: FastAPI) -> None:
    """Only the test cleanup uses replica mode; the app's pool stays in origin mode."""
    with identity_app.state.db_engine.connect() as connection:
        role = connection.execute(text("SHOW session_replication_role")).scalar_one()

    assert role == "origin"


# Transactional writes ------------------------------------------------------------------


def test_audit_event_rolls_back_with_its_transaction(identity_engine: Engine) -> None:
    with Session(identity_engine) as session:
        AuditService().record(session, action="test.rolled_back", resource_type="test")
        session.flush()  # the INSERT reached the database inside the transaction
        session.rollback()

    assert audit_count(identity_engine) == 0


def test_audit_event_is_discarded_when_the_audited_change_fails(identity_engine: Engine) -> None:
    with Session(identity_engine) as session:
        session.add(User(email="Not-Normalized@Example.com", password_hash="x", full_name="X"))
        AuditService().record(session, action="identity.user.registered", resource_type="user")
        with pytest.raises(IntegrityError, match="ck_users_email_normalized"):
            session.commit()

    assert audit_count(identity_engine) == 0
