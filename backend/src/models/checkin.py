"""Pydantic models for journey check-ins and EventBridge Scheduler payloads."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CheckInStatus = Literal["PENDING", "CONFIRMED", "MISSED", "CANCELLED"]
CheckInSource = Literal["APP", "SOS", "SYSTEM"]
ScheduledEventType = Literal["CHECKIN_REMINDER", "CHECKIN_DEADLINE", "ESCALATION_STEP"]


class CheckIn(BaseModel):
    """Stored item matching docs/database_design.md CheckIns table."""

    journey_id: str = Field(min_length=1)
    checkin_id: str = Field(min_length=1)
    sequence: int = Field(ge=1)
    status: CheckInStatus = "PENDING"
    due_at: str
    reminder_at: str
    confirmed_at: str | None = None
    source: CheckInSource = "SYSTEM"
    scheduler_name: str
    reminder_scheduler_name: str | None = None
    journey_version: int = Field(ge=1)
    created_at: str


class CurrentCheckInSummary(BaseModel):
    """Summary of the journey's active/latest check-in returned on journey APIs."""

    checkin_id: str
    sequence: int
    status: CheckInStatus
    due_at: str
    reminder_at: str
    confirmed_at: str | None = None

    @classmethod
    def from_record(cls, record: CheckIn) -> CurrentCheckInSummary:
        return cls(
            checkin_id=record.checkin_id,
            sequence=record.sequence,
            status=record.status,
            due_at=record.due_at,
            reminder_at=record.reminder_at,
            confirmed_at=record.confirmed_at,
        )


class ConfirmCheckInRequest(BaseModel):
    """Optional check-in ID for POST /api/v1/journeys/{id}/check-ins."""

    checkin_id: str | None = Field(default=None, min_length=1)


class ScheduledEventPayload(BaseModel):
    """Payload delivered by EventBridge Scheduler (docs/database_design.md §11)."""

    event_id: str = Field(min_length=1)
    journey_id: str = Field(min_length=1)
    checkin_id: str = Field(min_length=1)
    expected_journey_version: int = Field(ge=1)
    event_type: ScheduledEventType
    scheduled_for: str
