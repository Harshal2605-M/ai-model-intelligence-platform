"""baseline: empty schema before identity tables

Revision ID: a8b8fe2caa92
Revises:
Create Date: 2026-12-09 11:42:04.923127+00:00

Intentionally empty: establishes the migration history (the alembic_version table)
so that the first schema migration (identity tables, T3) has a known parent.
"""

from collections.abc import Sequence

revision: str = "a8b8fe2caa92"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
