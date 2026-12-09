"""Column and constraint conventions, verified by compiling PostgreSQL DDL.

The probe model uses its own declarative base configured from `Base`, so it is
never added to the application's `Base.metadata` (which Alembic compares).
"""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, MetaData, String, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.schema import CreateTable

from app.infrastructure.database import (
    NAMING_CONVENTION,
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class _ProbeBase(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = Base.type_annotation_map


class _Parent(UUIDPrimaryKeyMixin, TimestampMixin, _ProbeBase):
    __tablename__ = "probe_parents"
    __table_args__ = (UniqueConstraint("name"),)

    name: Mapped[str] = mapped_column(String(50))
    happened_at: Mapped[datetime | None]


class _Child(UUIDPrimaryKeyMixin, CreatedAtMixin, _ProbeBase):
    __tablename__ = "probe_children"

    parent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("probe_parents.id"), index=True)


def _ddl(model: type[_ProbeBase]) -> str:
    return str(CreateTable(model.__table__).compile(dialect=postgresql.dialect()))  # type: ignore[arg-type]


def test_base_metadata_uses_naming_convention() -> None:
    assert Base.metadata.naming_convention == NAMING_CONVENTION


def test_application_metadata_contains_only_approved_t3_tables() -> None:
    # T3 adds identity and audit tables only; projects and later domains come in T4+.
    import app.model_registry  # noqa: F401 - registers every model

    assert set(Base.metadata.tables) == {
        "users",
        "platform_roles",
        "user_platform_roles",
        "refresh_sessions",
        "email_verification_tokens",
        "audit_events",
    }


def test_uuid_primary_key_convention() -> None:
    ddl = _ddl(_Parent)

    assert "id UUID DEFAULT gen_random_uuid() NOT NULL" in ddl
    assert "CONSTRAINT pk_probe_parents PRIMARY KEY (id)" in ddl
    column = _Parent.__table__.c.id
    assert column.default is not None
    assert isinstance(column.default.arg, type(uuid.uuid4)) or callable(column.default.arg)


def test_timestamp_conventions_are_timezone_aware() -> None:
    ddl = _ddl(_Parent)

    assert "created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in ddl
    assert "updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in ddl
    # Any bare `Mapped[datetime]` is TIMESTAMPTZ too, not just the mixin columns.
    assert "happened_at TIMESTAMP WITH TIME ZONE" in ddl
    assert _Parent.__table__.c.updated_at.onupdate is not None
    assert "updated_at" not in _ddl(_Child)


def test_constraint_and_index_names_follow_convention() -> None:
    parent_ddl = _ddl(_Parent)
    child_ddl = _ddl(_Child)

    assert "CONSTRAINT uq_probe_parents_name UNIQUE (name)" in parent_ddl
    assert "CONSTRAINT fk_probe_children_parent_id_probe_parents FOREIGN KEY" in child_ddl
    assert {index.name for index in _Child.__table__.indexes} == {"ix_probe_children_parent_id"}
