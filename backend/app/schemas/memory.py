"""Pydantic contracts for user memory APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import AliasChoices, Field

from app.models.enums import MemoryType
from app.schemas.common import APIModel


class MemoryRead(APIModel):
    """A privacy-scoped memory visible to its owner."""

    id: UUID
    trip_id: UUID | None
    memory_type: MemoryType
    content: str
    metadata_: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("metadata_", "metadata"),
        serialization_alias="metadata",
    )
    importance: float
    last_used_at: datetime | None
    use_count: int
    source: str
    created_at: datetime
    updated_at: datetime


class MemoryCreate(APIModel):
    """Validated request to store a user-stated memory."""

    trip_id: UUID | None = None
    memory_type: MemoryType
    content: str = Field(min_length=1, max_length=4000)
    metadata_: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("metadata_", "metadata"),
        serialization_alias="metadata",
    )
    importance: float = Field(default=0.5, ge=0, le=1)
    source: str = Field(default="user_stated", min_length=1, max_length=50)


class MemorySearchRequest(APIModel):
    """Text search request for a user's memories."""

    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=10, ge=1, le=100)
    memory_type: MemoryType | None = None
    types: list[MemoryType] = Field(default_factory=list)
    min_similarity: float = Field(default=0.25, ge=-1, le=1)


class MemorySearchItem(MemoryRead):
    """One vector-search match with a cosine similarity score."""

    similarity: float
    score: float


class MemoryHit(APIModel):
    """A ranked match returned by planning-time memory retrieval."""

    memory: MemoryRead
    similarity: float
    score: float


class MemoryContext(APIModel):
    """Bounded, typed memory context injected into a planning run."""

    preferences: list[str] = Field(default_factory=list)
    past_trips: list[str] = Field(default_factory=list)
    lessons: list[str] = Field(default_factory=list)
    applied_defaults: dict[str, Any] = Field(default_factory=dict)
    memory_ids: list[UUID] = Field(default_factory=list)
