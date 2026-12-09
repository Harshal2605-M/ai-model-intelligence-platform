"""Declarative base, constraint naming convention and column conventions.

Every ORM model inherits from `Base`, so Alembic sees one `Base.metadata`.
Conventions (docs/DATABASE_SCHEMA.md section 1):
- UUID primary keys.
- Every `datetime` column is `TIMESTAMPTZ`; the connection time zone is UTC.
- Constraints get deterministic names so migrations can reference/drop them.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, MetaData, Uuid, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Deterministic constraint names. Without these PostgreSQL invents names, and a
# later migration cannot reliably drop or alter the constraint.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    # A bare `Mapped[datetime]` or `Mapped[uuid.UUID]` maps to these types, so a
    # model cannot accidentally declare a timezone-naive timestamp.
    type_annotation_map = {  # noqa: RUF012 - SQLAlchemy reads this class attribute
        datetime: DateTime(timezone=True),
        uuid.UUID: Uuid(as_uuid=True),
    }


class UUIDPrimaryKeyMixin:
    """`id UUID PRIMARY KEY`, generated in Python and, for raw SQL inserts, by PostgreSQL."""

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


class CreatedAtMixin:
    """`created_at TIMESTAMPTZ NOT NULL`, set by the database at insert time."""

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TimestampMixin(CreatedAtMixin):
    """`created_at` and `updated_at`; `updated_at` is refreshed on every ORM update."""

    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
