"""AuditService: the only writer of `audit_events` (docs/DECISIONS.md).

Other modules call `record` inside their own transaction, so an audit event is
committed or rolled back together with the change it describes.
"""

import uuid
from collections.abc import Mapping
from typing import Any

from sqlalchemy.orm import Session

from app.core.redaction import redact_value
from app.modules.reporting.models import AuditEvent


def _redacted(values: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if values is None:
        return None
    redacted: dict[str, Any] = redact_value(values)
    return redacted


class AuditService:
    """Append-only audit writer. It never updates or deletes events."""

    def record(
        self,
        session: Session,
        *,
        action: str,
        resource_type: str,
        resource_id: uuid.UUID | None = None,
        user_id: uuid.UUID | None = None,
        project_id: uuid.UUID | None = None,
        old_values: Mapping[str, Any] | None = None,
        new_values: Mapping[str, Any] | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> AuditEvent:
        """Add an audit event to the caller's session; the caller commits.

        Values pass through redaction, so a secret-named key (`password`, `token`, ...)
        is stored as `[REDACTED]` even if a caller passes it by mistake. Callers
        should still pass only what an auditor needs. `ip_address` stays NULL until
        a retention and trusted-proxy policy is approved (T3-D13).
        """
        event = AuditEvent(
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            user_id=user_id,
            project_id=project_id,
            old_values=_redacted(old_values),
            new_values=_redacted(new_values),
            event_metadata=_redacted(metadata),
        )
        session.add(event)
        return event
