"""Pydantic models for NotificationOutbox records and notification history API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from src.domain.notification_templates import TemplateKey
from src.models.contact import NotificationChannel

OutboxStatus = Literal["PENDING", "SENDING", "SENT", "FAILED"]


class NotificationOutboxItem(BaseModel):
    """Stored item matching docs/database_design.md NotificationOutbox table."""

    notification_id: str = Field(min_length=1)
    journey_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    event_id: str = Field(min_length=1)
    recipient_contact_id: str = Field(min_length=1)
    channel: NotificationChannel
    template_key: TemplateKey
    payload: dict[str, Any] = Field(default_factory=dict)
    status: OutboxStatus = "PENDING"
    attempt_count: int = Field(default=0, ge=0)
    next_attempt_at: str | None = None
    provider_message_id: str | None = None
    last_error_code: str | None = None
    created_at: str
    updated_at: str


class NotificationHistoryItem(BaseModel):
    """Sanitized notification record exposed to the journey owner."""

    notification_id: str
    journey_id: str
    event_id: str
    recipient_contact_id: str
    channel: NotificationChannel
    template_key: TemplateKey
    status: OutboxStatus
    attempt_count: int
    provider_message_id: str | None = None
    last_error_code: str | None = None
    created_at: str
    updated_at: str

    @classmethod
    def from_record(cls, record: NotificationOutboxItem) -> NotificationHistoryItem:
        return cls(
            notification_id=record.notification_id,
            journey_id=record.journey_id,
            event_id=record.event_id,
            recipient_contact_id=record.recipient_contact_id,
            channel=record.channel,
            template_key=record.template_key,
            status=record.status,
            attempt_count=record.attempt_count,
            provider_message_id=record.provider_message_id,
            last_error_code=record.last_error_code,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )


class NotificationHistoryResponse(BaseModel):
    """Response model for GET /api/v1/journeys/{id}/notifications."""

    items: list[NotificationHistoryItem]
