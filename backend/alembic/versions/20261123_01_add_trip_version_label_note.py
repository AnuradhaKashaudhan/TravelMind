"""Add mutable label and note metadata to immutable trip versions.

Revision ID: 20261123_01
Revises: 20261118_01
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261123_01"
down_revision: str | None = "20261118_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add only the version label and note columns."""
    op.add_column(
        "trip_versions",
        sa.Column("label", sa.String(length=200), nullable=True),
    )
    op.add_column("trip_versions", sa.Column("note", sa.Text(), nullable=True))


def downgrade() -> None:
    """Remove version label and note columns."""
    op.drop_column("trip_versions", "note")
    op.drop_column("trip_versions", "label")
