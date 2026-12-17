"""Pydantic model for persisted API idempotency records."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class IdempotencyRecord(BaseModel):
    """Stored item matching docs/database_design.md IdempotencyRecords table."""

    idempotency_key: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    operation: str = Field(min_length=1)
    request_hash: str = Field(min_length=1)
    status_code: int = Field(ge=200, le=599)
    response_snapshot: dict[str, Any]
    created_at: str
    expires_at_epoch: int
