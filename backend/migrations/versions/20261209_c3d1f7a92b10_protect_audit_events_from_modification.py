"""protect audit_events from update, delete and truncate

Adds database-level append-only protection to `audit_events`:
- a BEFORE UPDATE OR DELETE row trigger, and
- a BEFORE TRUNCATE statement trigger,
both of which raise an `insufficient_privilege` (SQLSTATE 42501) error.

This complements AuditService, which only ever inserts. A database owner or
superuser can still disable triggers or alter the schema; see
docs/DATABASE_SCHEMA.md (audit_events).

Revision ID: c3d1f7a92b10
Revises: af4899ecacca
Create Date: 2026-12-09 15:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c3d1f7a92b10"
down_revision: str | None = "af4899ecacca"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = "audit_events_reject_modification"


def upgrade() -> None:
    op.execute(
        f"""
        CREATE FUNCTION {FUNCTION}() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only: % is not allowed', TG_OP
                USING ERRCODE = 'insufficient_privilege',
                      HINT = 'Audit events can only be inserted.';
        END;
        $$
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER audit_events_reject_update_delete
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION {FUNCTION}()
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER audit_events_reject_truncate
        BEFORE TRUNCATE ON audit_events
        FOR EACH STATEMENT EXECUTE FUNCTION {FUNCTION}()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_events_reject_truncate ON audit_events")
    op.execute("DROP TRIGGER audit_events_reject_update_delete ON audit_events")
    op.execute(f"DROP FUNCTION {FUNCTION}()")
