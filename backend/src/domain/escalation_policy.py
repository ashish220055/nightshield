"""Configurable escalation policy and deterministic notification ID helpers."""

from __future__ import annotations

from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, Field


class EscalationPolicy(BaseModel):
    """Policy governing escalation stages after a missed check-in."""

    max_escalation_level: int = Field(default=3, ge=1, le=5)
    step_interval_seconds: int = Field(default=180, ge=60, le=3600)


def build_deterministic_notification_id(
    *,
    event_id: str,
    recipient_contact_id: str,
    channel: str,
) -> str:
    """Derive a deterministic UUIDv5 so duplicate events map to one outbox record."""
    seed = f"nightshield:{event_id}:{recipient_contact_id}:{channel}"
    return str(uuid5(NAMESPACE_URL, seed))
