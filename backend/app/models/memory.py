"""User and trip memories with vector search support."""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import TimestampedModel
from app.models.enums import MemoryType
from app.models.types import enum_column


class _InsertContext(Protocol):
    """Subset of SQLAlchemy's insert context needed by the default function."""

    def get_current_parameters(self) -> dict[str, Any]:
        """Return the active insert parameters."""


def _content_hash_default(context: _InsertContext) -> str:
    """Derive the required uniqueness key from the memory content on insert."""
    content = context.get_current_parameters().get("content")
    if not isinstance(content, str):
        raise ValueError("TripMemory content is required to calculate content_hash")
    return sha256(content.encode("utf-8")).hexdigest()


class TripMemory(TimestampedModel):
    """A structured memory associated with a user and optionally a trip."""

    __tablename__ = "trip_memories"
    __table_args__ = (
        CheckConstraint(
            "importance >= 0 AND importance <= 1",
            name="ck_trip_memories_importance_range",
        ),
        CheckConstraint(
            "source IN ('system', 'user_stated', 'user_edit', 'run_outcome')",
            name="ck_trip_memories_source",
        ),
        UniqueConstraint(
            "user_id",
            "content_hash",
            name="uq_trip_memories_user_content_hash",
        ),
        Index(
            "ix_trip_memories_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_trip_memories_user_id", "user_id"),
        Index("ix_trip_memories_trip_id", "trip_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    trip_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("trips.id", ondelete="SET NULL")
    )
    memory_type: Mapped[MemoryType] = mapped_column(
        enum_column(MemoryType, "memory_type"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, default=dict, nullable=False
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(768))
    importance: Mapped[float] = mapped_column(
        Float, default=0.5, server_default="0.5", nullable=False
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    use_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    source: Mapped[str] = mapped_column(
        String(50), default="system", server_default="system", nullable=False
    )
    content_hash: Mapped[str] = mapped_column(
        String(64), default=_content_hash_default, nullable=False
    )

    trip: Mapped[Trip | None] = relationship(back_populates="memories")


if TYPE_CHECKING:
    from app.models.trip import Trip
