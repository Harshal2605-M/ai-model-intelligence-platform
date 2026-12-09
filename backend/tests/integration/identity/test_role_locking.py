"""Deterministic contention tests for platform-role changes (security review fixes).

Each test runs two role operations in two independent database sessions on two
threads. The first operation is paused inside `commit()`, i.e. after it has taken
its locks and made its change but before committing. The second operation is then
started, and the test waits until PostgreSQL reports it as blocked on a lock
before letting the first commit. The interleaving is therefore fixed, rather than
depending on scheduling as with `asyncio.gather`.
"""

import threading
import time
import uuid
from collections.abc import Callable, Iterator

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ErrorCode
from app.modules.identity.models import PlatformRole, User, UserPlatformRole
from app.modules.identity.service import PlatformRoleService, Principal
from app.modules.reporting.models import AuditEvent
from app.modules.reporting.service import AuditService

pytestmark = pytest.mark.integration

TIMEOUT_SECONDS = 10


# Synchronization helpers ----------------------------------------------------------


class Worker(threading.Thread):
    """Runs one operation and keeps its exception for the test to inspect."""

    def __init__(self, operation: Callable[[], object]) -> None:
        super().__init__(daemon=True)
        self._operation = operation
        self.error: BaseException | None = None

    def run(self) -> None:
        try:
            self._operation()
        except BaseException as exc:
            self.error = exc

    def finish(self) -> None:
        self.join(TIMEOUT_SECONDS)
        assert not self.is_alive(), "operation did not finish (possible deadlock)"


class PausedCommit:
    """Holds `session.commit()` until released, so the transaction keeps its locks."""

    def __init__(self, session: Session) -> None:
        self.holding_locks = threading.Event()
        self.release = threading.Event()
        original_commit = session.commit

        def commit() -> None:
            self.holding_locks.set()
            if not self.release.wait(TIMEOUT_SECONDS):
                raise TimeoutError("commit was never released")
            original_commit()

        session.commit = commit  # type: ignore[method-assign]

    def wait_until_holding_locks(self) -> None:
        assert self.holding_locks.wait(TIMEOUT_SECONDS), "first operation never reached commit"


def wait_until_a_session_is_blocked_on_a_lock(engine: Engine) -> None:
    deadline = time.monotonic() + TIMEOUT_SECONDS
    query = text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    while time.monotonic() < deadline:
        with engine.connect() as connection:
            if connection.execute(query).scalar_one() >= 1:
                return
        time.sleep(0.02)
    raise AssertionError("second operation never blocked on the first one's locks")


# Data helpers -------------------------------------------------------------------------


@pytest.fixture
def sessions(identity_engine: Engine) -> Iterator[tuple[Session, Session]]:
    first = Session(identity_engine, expire_on_commit=False)
    second = Session(identity_engine, expire_on_commit=False)
    # A bug that deadlocks or never releases must fail the test, not hang it.
    for session in (first, second):
        session.execute(text(f"SET lock_timeout = '{TIMEOUT_SECONDS}s'"))
        session.commit()
    try:
        yield first, second
    finally:
        first.close()
        second.close()


def role(db: Session, name: str) -> PlatformRole:
    return db.scalars(select(PlatformRole).where(PlatformRole.name == name)).one()


def make_user(db: Session, name: str, *, admin: bool) -> Principal:
    """Create a user and return the principal its request would have authenticated as."""
    user = User(id=uuid.uuid4(), email=f"{name}@example.com", password_hash="x", full_name=name)
    db.add(user)
    db.flush()
    roles = ["STANDARD_USER", *(["PLATFORM_ADMIN"] if admin else [])]
    for role_name in roles:
        db.add(UserPlatformRole(user_id=user.id, role_id=role(db, role_name).id))
    db.commit()
    return Principal(user=user, session_id=uuid.uuid4(), platform_roles=frozenset(roles))


def admin_ids(db: Session) -> set[uuid.UUID]:
    db.expire_all()
    statement = select(UserPlatformRole.user_id).where(
        UserPlatformRole.role_id == role(db, "PLATFORM_ADMIN").id
    )
    return set(db.scalars(statement))


def service(session: Session) -> PlatformRoleService:
    return PlatformRoleService(session=session, audit=AuditService())


def assert_app_error(error: BaseException | None, code: ErrorCode, status: int) -> None:
    assert isinstance(error, AppError), f"expected AppError, got {error!r}"
    assert error.code is code
    assert error.status_code == status


def run_contended(
    engine: Engine,
    first: Callable[[], object],
    first_session: Session,
    second: Callable[[], object],
) -> tuple[Worker, Worker]:
    """Run `first` up to its commit, start `second`, wait until it blocks, then release."""
    paused = PausedCommit(first_session)
    first_worker, second_worker = Worker(first), Worker(second)
    try:
        first_worker.start()
        paused.wait_until_holding_locks()
        second_worker.start()
        wait_until_a_session_is_blocked_on_a_lock(engine)
    finally:
        paused.release.set()
    first_worker.finish()
    second_worker.finish()
    return first_worker, second_worker


# Tests ------------------------------------------------------------------------------------


def test_demoted_admin_in_flight_revoke_is_rejected(
    identity_engine: Engine, db: Session, sessions: tuple[Session, Session]
) -> None:
    alice = make_user(db, "alice", admin=True)
    bob = make_user(db, "bob", admin=True)
    carol = make_user(db, "carol", admin=True)
    admin_role = role(db, "PLATFORM_ADMIN").id
    first, second = sessions

    demote_bob, bob_revokes_carol = run_contended(
        identity_engine,
        lambda: service(first).revoke(actor=alice, user_id=bob.user.id, role_id=admin_role),
        first,
        # Bob authenticated as an admin before his demotion committed.
        lambda: service(second).revoke(actor=bob, user_id=carol.user.id, role_id=admin_role),
    )

    assert demote_bob.error is None
    assert_app_error(bob_revokes_carol.error, ErrorCode.FORBIDDEN, 403)
    assert admin_ids(db) == {alice.user.id, carol.user.id}
    revocations = db.scalars(
        select(AuditEvent).where(AuditEvent.action == "identity.platform_role.revoked")
    ).all()
    assert [event.user_id for event in revocations] == [alice.user.id]


def test_demoted_admin_in_flight_assign_is_rejected(
    identity_engine: Engine, db: Session, sessions: tuple[Session, Session]
) -> None:
    alice = make_user(db, "alice", admin=True)
    bob = make_user(db, "bob", admin=True)
    mallory = make_user(db, "mallory", admin=False)
    admin_role = role(db, "PLATFORM_ADMIN").id
    first, second = sessions

    demote_bob, bob_promotes_mallory = run_contended(
        identity_engine,
        lambda: service(first).revoke(actor=alice, user_id=bob.user.id, role_id=admin_role),
        first,
        lambda: service(second).assign(actor=bob, user_id=mallory.user.id, role_id=admin_role),
    )

    assert demote_bob.error is None
    assert_app_error(bob_promotes_mallory.error, ErrorCode.FORBIDDEN, 403)
    assert admin_ids(db) == {alice.user.id}
    assigned = db.scalars(
        select(AuditEvent).where(AuditEvent.action == "identity.platform_role.assigned")
    ).all()
    assert assigned == []


def test_admins_revoking_each_other_leave_one_admin(
    identity_engine: Engine, db: Session, sessions: tuple[Session, Session]
) -> None:
    alice = make_user(db, "alice", admin=True)
    bob = make_user(db, "bob", admin=True)
    admin_role = role(db, "PLATFORM_ADMIN").id
    first, second = sessions

    alice_revokes_bob, bob_revokes_alice = run_contended(
        identity_engine,
        lambda: service(first).revoke(actor=alice, user_id=bob.user.id, role_id=admin_role),
        first,
        lambda: service(second).revoke(actor=bob, user_id=alice.user.id, role_id=admin_role),
    )

    assert alice_revokes_bob.error is None
    # Bob is no longer an admin once he holds the lock.
    assert_app_error(bob_revokes_alice.error, ErrorCode.FORBIDDEN, 403)
    assert admin_ids(db) == {alice.user.id}


def test_last_admin_count_is_rechecked_after_waiting(
    identity_engine: Engine, db: Session, sessions: tuple[Session, Session]
) -> None:
    alice = make_user(db, "alice", admin=True)
    bob = make_user(db, "bob", admin=True)
    admin_role = role(db, "PLATFORM_ADMIN").id
    first, second = sessions

    alice_revokes_bob, alice_revokes_herself = run_contended(
        identity_engine,
        lambda: service(first).revoke(actor=alice, user_id=bob.user.id, role_id=admin_role),
        first,
        # When it started there were two admins; after waiting only Alice remains.
        lambda: service(second).revoke(actor=alice, user_id=alice.user.id, role_id=admin_role),
    )

    assert alice_revokes_bob.error is None
    assert_app_error(alice_revokes_herself.error, ErrorCode.CONFLICT, 409)
    assert admin_ids(db) == {alice.user.id}


def test_operation_that_locked_first_completes_before_the_demotion(
    identity_engine: Engine, db: Session, sessions: tuple[Session, Session]
) -> None:
    """The opposite order is legitimate: Bob's assignment ran while he was an admin."""
    alice = make_user(db, "alice", admin=True)
    bob = make_user(db, "bob", admin=True)
    dave = make_user(db, "dave", admin=False)
    admin_role = role(db, "PLATFORM_ADMIN").id
    first, second = sessions

    bob_promotes_dave, demote_bob = run_contended(
        identity_engine,
        lambda: service(first).assign(actor=bob, user_id=dave.user.id, role_id=admin_role),
        first,
        # The exclusive lock waits for Bob's shared lock.
        lambda: service(second).revoke(actor=alice, user_id=bob.user.id, role_id=admin_role),
    )

    assert bob_promotes_dave.error is None
    assert demote_bob.error is None
    assert admin_ids(db) == {alice.user.id, dave.user.id}


def test_concurrent_assignments_by_admins_do_not_block_each_other(
    db: Session, sessions: tuple[Session, Session]
) -> None:
    """Shared locks: two assignments proceed while both transactions are open."""
    alice = make_user(db, "alice", admin=True)
    erin = make_user(db, "erin", admin=False)
    frank = make_user(db, "frank", admin=False)
    admin_role = role(db, "PLATFORM_ADMIN").id
    first, second = sessions
    paused = PausedCommit(first)
    worker = Worker(
        lambda: service(first).assign(actor=alice, user_id=erin.user.id, role_id=admin_role)
    )
    try:
        worker.start()
        paused.wait_until_holding_locks()
        # Runs to completion on this thread while the first still holds its lock.
        service(second).assign(actor=alice, user_id=frank.user.id, role_id=admin_role)
    finally:
        paused.release.set()
    worker.finish()

    assert worker.error is None
    assert admin_ids(db) == {alice.user.id, erin.user.id, frank.user.id}
