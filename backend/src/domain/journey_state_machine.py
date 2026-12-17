"""Explicit journey state machine enforcing allowed transitions."""

from __future__ import annotations

from typing import Literal

from src.shared.errors import ConflictError

JourneyStatus = Literal[
    "DRAFT",
    "ACTIVE",
    "OVERDUE",
    "ESCALATING",
    "SAFE",
    "CANCELLED",
    "EXPIRED",
]

JourneyAction = Literal[
    "start",
    "checkin_confirmed",
    "deadline_missed",
    "escalate",
    "escalation_step",
    "sos",
    "safe_arrival",
    "cancel",
    "expire",
]

TERMINAL_STATES: frozenset[JourneyStatus] = frozenset({"SAFE", "CANCELLED", "EXPIRED"})
ACTIVE_GUARDED_STATES: frozenset[JourneyStatus] = frozenset({"ACTIVE", "OVERDUE", "ESCALATING"})

ALLOWED_TRANSITIONS: dict[tuple[JourneyStatus, JourneyAction], JourneyStatus] = {
    ("DRAFT", "start"): "ACTIVE",
    ("DRAFT", "cancel"): "CANCELLED",
    ("ACTIVE", "checkin_confirmed"): "ACTIVE",
    ("ACTIVE", "deadline_missed"): "OVERDUE",
    ("ACTIVE", "sos"): "ESCALATING",
    ("ACTIVE", "safe_arrival"): "SAFE",
    ("ACTIVE", "cancel"): "CANCELLED",
    ("ACTIVE", "expire"): "EXPIRED",
    ("OVERDUE", "checkin_confirmed"): "ACTIVE",
    ("OVERDUE", "escalate"): "ESCALATING",
    ("OVERDUE", "sos"): "ESCALATING",
    ("OVERDUE", "safe_arrival"): "SAFE",
    ("OVERDUE", "cancel"): "CANCELLED",
    ("OVERDUE", "expire"): "EXPIRED",
    ("ESCALATING", "checkin_confirmed"): "ACTIVE",
    ("ESCALATING", "escalation_step"): "ESCALATING",
    ("ESCALATING", "safe_arrival"): "SAFE",
    ("ESCALATING", "cancel"): "CANCELLED",
    ("ESCALATING", "expire"): "EXPIRED",
}


def is_terminal_state(status: JourneyStatus) -> bool:
    """Return True if status is a terminal journey state."""
    return status in TERMINAL_STATES


def is_active_guarded_state(status: JourneyStatus) -> bool:
    """Return True if status holds the user's active_journey_id lock."""
    return status in ACTIVE_GUARDED_STATES


def resolve_transition(current_status: JourneyStatus, action: JourneyAction) -> JourneyStatus:
    """Validate and resolve the target state for (current_status, action)."""
    next_status = ALLOWED_TRANSITIONS.get((current_status, action))
    if next_status is None:
        raise ConflictError(
            f"Cannot perform '{action}' when journey is in '{current_status}' state.",
            code="INVALID_STATE_TRANSITION",
        )
    return next_status
