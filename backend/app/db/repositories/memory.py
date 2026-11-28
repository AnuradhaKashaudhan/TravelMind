"""Memory repository, including pgvector cosine similarity search."""

from collections.abc import Sequence
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories.base import BaseRepository
from app.models.enums import MemoryType
from app.models.memory import TripMemory


class MemoryRepository(BaseRepository[TripMemory]):
    """CRUD and cosine similarity search for stored trip memories."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize the repository for trip memories."""
        super().__init__(session, TripMemory)

    async def create_or_get(
        self,
        *,
        user_id: UUID,
        trip_id: UUID | None,
        memory_type: MemoryType,
        content: str,
        content_hash: str,
        metadata_: dict[str, Any],
        embedding: list[float] | None,
    ) -> TripMemory:
        """Insert a user-scoped memory once, returning its existing row on conflict."""
        statement = (
            insert(TripMemory)
            .values(
                user_id=user_id,
                trip_id=trip_id,
                memory_type=memory_type,
                content=content,
                content_hash=content_hash,
                metadata_=metadata_,
                embedding=embedding,
            )
            .on_conflict_do_nothing(constraint="uq_trip_memories_user_content_hash")
            .returning(TripMemory.id)
        )
        memory_id = await self.session.scalar(statement)
        if memory_id is not None:
            memory = await self.session.get(TripMemory, memory_id)
            if memory is None:
                raise RuntimeError("Inserted memory could not be reloaded")
            return memory

        existing = await self.session.scalar(
            select(TripMemory).where(
                TripMemory.user_id == user_id,
                TripMemory.content_hash == content_hash,
            )
        )
        if existing is None:
            raise RuntimeError("Memory insert conflicted without an existing row")
        return existing

    async def similarity_search(
        self,
        embedding: Sequence[float],
        *,
        limit: int = 10,
        user_id: UUID | None = None,
        trip_id: UUID | None = None,
    ) -> list[tuple[TripMemory, float]]:
        """Return nearest memories as (record, cosine-similarity) pairs."""
        if len(embedding) != 768:
            raise ValueError("embedding must contain exactly 768 dimensions")
        if limit < 1 or limit > 1000:
            raise ValueError("limit must be between 1 and 1000")
        distance = TripMemory.embedding.cosine_distance(list(embedding))
        statement = select(
            TripMemory,
            distance.label("distance"),
        ).where(TripMemory.embedding.is_not(None))
        if user_id is not None:
            statement = statement.where(TripMemory.user_id == user_id)
        if trip_id is not None:
            statement = statement.where(TripMemory.trip_id == trip_id)
        result = await self.session.execute(statement.order_by(distance).limit(limit))
        rows = cast(
            Sequence[tuple[TripMemory, float]],
            result.all(),
        )
        return [
            (memory, float(1 - cosine_distance)) for memory, cosine_distance in rows
        ]
