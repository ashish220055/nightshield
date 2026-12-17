"""Pydantic models for journeys, journey audit events, and API requests/responses."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from src.domain.journey_state_machine import JourneyStatus
from src.models.checkin import CurrentCheckInSummary


class Journey(BaseModel):
    """Stored item matching docs/database_design.md Journeys table."""

    journey_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    status: JourneyStatus
    origin_label: str | None = Field(default=None, max_length=160)
    destination_label: str = Field(min_length=1, max_length=160)
    started_at: str | None = None
    expected_arrival_at: str
    checkin_interval_seconds: int = Field(ge=60, le=7200)
    grace_period_seconds: int = Field(ge=60, le=1800)
    next_checkin_due_at: str | None = None
    current_checkin_id: str | None = None
    escalation_level: int = Field(default=0, ge=0)
    contact_ids: list[str] = Field(min_length=1)
    location_sharing_enabled: bool = False
    share_expires_at: str | None = None
    version: int = Field(default=1, ge=1)
    created_at: str
    updated_at: str
    completed_at: str | None = None
    cancelled_at: str | None = None


class JourneyEvent(BaseModel):
    """Stored audit event matching docs/database_design.md JourneyEvents table."""

    journey_id: str = Field(min_length=1)
    occurred_at_event_id: str = Field(min_length=1)
    event_id: str = Field(min_length=1)
    event_type: str = Field(min_length=1)
    actor_type: str = Field(min_length=1)
    summary: str = Field(min_length=1, max_length=300)
    metadata: dict[str, Any] = Field(default_factory=dict)
    occurred_at: str


class CreateJourneyRequest(BaseModel):
    """Validated request body for POST /api/v1/journeys."""

    origin_label: str | None = Field(default=None, max_length=160)
    destination_label: str = Field(min_length=1, max_length=160)
    expected_arrival_at: datetime
    checkin_interval_seconds: int = Field(ge=60, le=7200)
    grace_period_seconds: int = Field(ge=60, le=1800)
    contact_ids: list[str] = Field(min_length=1, max_length=10)
    location_sharing_enabled: bool = False
    start_immediately: bool = True

    @field_validator("origin_label")
    @classmethod
    def normalize_origin(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None

    @field_validator("destination_label")
    @classmethod
    def normalize_destination(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("destination_label cannot be blank.")
        return trimmed

    @field_validator("expected_arrival_at")
    @classmethod
    def require_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("expected_arrival_at must be a timezone-aware ISO-8601 timestamp.")
        return value.astimezone(UTC)

    @field_validator("contact_ids")
    @classmethod
    def deduplicate_contacts(cls, value: list[str]) -> list[str]:
        deduped: list[str] = []
        for item in value:
            cleaned = item.strip()
            if cleaned and cleaned not in deduped:
                deduped.append(cleaned)
        if not deduped:
            raise ValueError("At least one trusted contact ID is required.")
        return deduped


class CancelJourneyRequest(BaseModel):
    """Optional cancellation context for POST /api/v1/journeys/{id}/cancel."""

    reason: str | None = Field(default=None, max_length=200)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class TriggerSosRequest(BaseModel):
    """Confirmed SOS payload for POST /api/v1/journeys/{id}/sos."""

    confirmed: bool
    note: str | None = Field(default=None, max_length=280)

    @field_validator("confirmed")
    @classmethod
    def require_explicit_confirmation(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Explicit confirmation (confirmed=true) is required to trigger SOS.")
        return value

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class JourneyResponse(BaseModel):
    """API representation of a journey."""

    journey_id: str
    user_id: str
    status: JourneyStatus
    origin_label: str | None = None
    destination_label: str
    started_at: str | None = None
    expected_arrival_at: str
    checkin_interval_seconds: int
    grace_period_seconds: int
    next_checkin_due_at: str | None = None
    current_checkin_id: str | None = None
    escalation_level: int
    contact_ids: list[str]
    location_sharing_enabled: bool
    share_expires_at: str | None = None
    version: int
    created_at: str
    updated_at: str
    completed_at: str | None = None
    cancelled_at: str | None = None
    current_checkin: CurrentCheckInSummary | None = None

    @classmethod
    def from_record(
        cls,
        record: Journey,
        *,
        current_checkin: CurrentCheckInSummary | None = None,
    ) -> JourneyResponse:
        return cls(**record.model_dump(), current_checkin=current_checkin)


class JourneyListResponse(BaseModel):
    """Paginated response for GET /api/v1/journeys."""

    items: list[JourneyResponse]
    next_token: str | None = None


class JourneyEventResponse(BaseModel):
    """Sanitized event returned by GET /api/v1/journeys/{id}/events."""

    event_id: str
    event_type: str
    actor_type: str
    summary: str
    metadata: dict[str, Any]
    occurred_at: str

    @classmethod
    def from_record(cls, record: JourneyEvent) -> JourneyEventResponse:
        return cls(
            event_id=record.event_id,
            event_type=record.event_type,
            actor_type=record.actor_type,
            summary=record.summary,
            metadata=record.metadata,
            occurred_at=record.occurred_at,
        )


class JourneyEventListResponse(BaseModel):
    """Response for GET /api/v1/journeys/{id}/events."""

    items: list[JourneyEventResponse]
