"""Audit table (docs/DATABASE_SCHEMA.md: audit_events), owned by Reporting & Audit."""

import uuid
from typing import Any

from sqlalchemy import Index, String
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class AuditEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Append-only record of a sensitive action.

    There are deliberately no foreign keys: audit history must outlive the users,
    projects and resources it describes.
    """

    __tablename__ = "audit_events"

    # NULL for platform-level events.
    project_id: Mapped[uuid.UUID | None]
    # NULL for system actions (for example the bootstrap CLI).
    user_id: Mapped[uuid.UUID | None]
    action: Mapped[str] = mapped_column(String(120))
    resource_type: Mapped[str] = mapped_column(String(100))
    resource_id: Mapped[uuid.UUID | None]
    old_values: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    new_values: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ip_address: Mapped[str | None] = mapped_column(INET)
    # `metadata` is reserved on declarative classes, so the attribute is renamed.
    event_metadata: Mapped[dict[str, Any] | None] = mapped_column("metadata", JSONB)


Index(
    "ix_audit_events_project_id_created_at",
    AuditEvent.project_id,
    AuditEvent.created_at.desc(),
)
Index("ix_audit_events_resource_type_resource_id", AuditEvent.resource_type, AuditEvent.resource_id)
