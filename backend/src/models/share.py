"""Pydantic models for temporary share links and public allowlisted responses."""

from __future__ import annotations

from pydantic import BaseModel, Field

from src.domain.journey_state_machine import JourneyStatus
from src.models.location import PublicLocationView


class SharePermissions(BaseModel):
    """Explicit share allowlist permissions."""

    include_location: bool = False
    include_destination: bool = True


class ShareLink(BaseModel):
    """Stored item matching docs/database_design.md ShareLinks table."""

    token_hash: str = Field(min_length=64, max_length=64)
    share_id: str = Field(min_length=1)
    journey_id: str = Field(min_length=1)
    owner_user_id: str = Field(min_length=1)
    permissions: SharePermissions
    expires_at: str
    expires_at_epoch: int
    revoked: bool = False
    created_at: str
    last_accessed_at: str | None = None


class CreateShareRequest(BaseModel):
    """Validated request body for POST /api/v1/journeys/{id}/shares."""

    expires_in_seconds: int = Field(default=3600, ge=60, le=86400)
    include_location: bool = False
    include_destination: bool = True


class ShareSummaryResponse(BaseModel):
    """Owner-visible share metadata (never exposes token_hash or raw token)."""

    share_id: str
    journey_id: str
    permissions: SharePermissions
    expires_at: str
    revoked: bool
    created_at: str
    last_accessed_at: str | None = None

    @classmethod
    def from_record(cls, record: ShareLink) -> ShareSummaryResponse:
        return cls(
            share_id=record.share_id,
            journey_id=record.journey_id,
            permissions=record.permissions,
            expires_at=record.expires_at,
            revoked=record.revoked,
            created_at=record.created_at,
            last_accessed_at=record.last_accessed_at,
        )


class CreateShareResponse(ShareSummaryResponse):
    """One-time response on share creation returning the opaque bearer token."""

    token: str
    share_path: str


class ShareListResponse(BaseModel):
    """Response model for GET /api/v1/journeys/{id}/shares."""

    items: list[ShareSummaryResponse]


class PublicShareResponse(BaseModel):
    """Strict allowlist returned by GET /api/v1/public/shares/{token}."""

    status: JourneyStatus
    status_message: str
    destination_label: str | None = None
    started_at: str | None = None
    expected_arrival_at: str
    next_checkin_due_at: str | None = None
    last_updated_at: str
    location: PublicLocationView | None = None
