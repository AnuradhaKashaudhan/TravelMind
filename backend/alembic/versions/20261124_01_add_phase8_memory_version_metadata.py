"""Add memory retention and trip-version lineage metadata.

Revision ID: 20261124_01
Revises: 20261123_01
"""

from collections.abc import Sequence
from hashlib import sha256
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Connection

from alembic import op

revision: str = "20261124_01"
down_revision: str | None = "20261123_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _backfill_memory_hashes(connection: Connection) -> None:
    """Hash existing content and retain the newest row for each user/hash pair."""
    memories = sa.table(
        "trip_memories",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("user_id", sa.Uuid(as_uuid=True)),
        sa.column("content", sa.Text()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("content_hash", sa.String(length=64)),
    )
    update_hash = (
        sa.update(memories)
        .where(memories.c.id == sa.bindparam("_memory_id"))
        .values(content_hash=sa.bindparam("_content_hash"))
    )
    seen: set[tuple[UUID, str]] = set()
    duplicate_ids: list[UUID] = []
    result = connection.execute(
        sa.select(
            memories.c.id,
            memories.c.user_id,
            memories.c.content,
        ).order_by(
            memories.c.user_id,
            memories.c.created_at.desc(),
            memories.c.id.desc(),
        )
    )
    while batch := result.fetchmany(500):
        updates: list[dict[str, Any]] = []
        for memory_id, user_id, content in batch:
            content_hash = sha256(content.encode("utf-8")).hexdigest()
            updates.append(
                {"_memory_id": memory_id, "_content_hash": content_hash}
            )
            key = (user_id, content_hash)
            if key in seen:
                duplicate_ids.append(memory_id)
            else:
                seen.add(key)
        connection.execute(update_hash, updates)

    for start in range(0, len(duplicate_ids), 500):
        connection.execute(
            sa.delete(memories).where(
                memories.c.id.in_(duplicate_ids[start : start + 500])
            )
        )


def upgrade() -> None:
    """Add missing version and memory metadata with safe existing-row backfills."""
    op.add_column(
        "trip_versions",
        sa.Column(
            "parent_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("trip_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "trip_versions",
        sa.Column(
            "source_run_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("agent_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "trip_versions",
        sa.Column(
            "change_type",
            sa.String(length=50),
            server_default="initial",
            nullable=False,
        ),
    )
    op.add_column(
        "trip_versions",
        sa.Column(
            "change_summary",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_trip_versions_change_type",
        "trip_versions",
        "change_type IN ('initial', 'replan', 'manual_edit', 'restore')",
    )

    op.add_column(
        "user_preferences",
        sa.Column(
            "memory_enabled",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
    )

    op.add_column(
        "trip_memories",
        sa.Column(
            "importance",
            sa.Float(),
            server_default="0.5",
            nullable=False,
        ),
    )
    op.add_column(
        "trip_memories",
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "trip_memories",
        sa.Column("use_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "trip_memories",
        sa.Column(
            "source",
            sa.String(length=50),
            server_default="system",
            nullable=False,
        ),
    )
    op.add_column(
        "trip_memories",
        sa.Column("content_hash", sa.String(length=64), nullable=True),
    )
    _backfill_memory_hashes(op.get_bind())
    op.alter_column("trip_memories", "content_hash", nullable=False)
    op.create_check_constraint(
        "ck_trip_memories_importance_range",
        "trip_memories",
        "importance >= 0 AND importance <= 1",
    )
    op.create_check_constraint(
        "ck_trip_memories_source",
        "trip_memories",
        "source IN ('system', 'user_stated', 'user_edit', 'run_outcome')",
    )
    op.create_unique_constraint(
        "uq_trip_memories_user_content_hash",
        "trip_memories",
        ["user_id", "content_hash"],
    )


def downgrade() -> None:
    """Remove only the metadata added by this revision."""
    op.drop_constraint(
        "uq_trip_memories_user_content_hash",
        "trip_memories",
        type_="unique",
    )
    op.drop_constraint(
        "ck_trip_memories_source",
        "trip_memories",
        type_="check",
    )
    op.drop_constraint(
        "ck_trip_memories_importance_range",
        "trip_memories",
        type_="check",
    )
    op.drop_column("trip_memories", "content_hash")
    op.drop_column("trip_memories", "source")
    op.drop_column("trip_memories", "use_count")
    op.drop_column("trip_memories", "last_used_at")
    op.drop_column("trip_memories", "importance")
    op.drop_column("user_preferences", "memory_enabled")

    op.drop_constraint(
        "ck_trip_versions_change_type",
        "trip_versions",
        type_="check",
    )
    op.drop_column("trip_versions", "change_summary")
    op.drop_column("trip_versions", "change_type")
    op.drop_column("trip_versions", "source_run_id")
    op.drop_column("trip_versions", "parent_version_id")
