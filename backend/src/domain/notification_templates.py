"""Approved, non-alarmist notification message templates."""

from __future__ import annotations

from typing import Any, Literal

TemplateKey = Literal[
    "ESCALATION_MISSED_CHECKIN",
    "ESCALATION_FOLLOWUP_OKAY",
    "ESCALATION_FALSE_ALARM",
    "SOS_ALERT",
]


def render_notification_message(template_key: TemplateKey, payload: dict[str, Any]) -> str:
    """Render safe notification text without raw tokens or coordinates."""
    traveller = str(payload.get("traveller_name") or "A NightShield traveller")
    destination = str(payload.get("destination_label") or "their destination")
    stage = payload.get("escalation_level", 1)

    if template_key == "ESCALATION_MISSED_CHECKIN":
        return (
            f"NightShield notice (stage {stage}): {traveller} missed a scheduled check-in "
            f"on their trip to {destination}. This indicates they have not responded yet "
            f"and is not confirmed proof of an emergency."
        )
    if template_key == "ESCALATION_FOLLOWUP_OKAY":
        return (
            f"NightShield update: {traveller} has checked in or confirmed safe arrival "
            f"for their trip to {destination}."
        )
    if template_key == "ESCALATION_FALSE_ALARM":
        return (
            f"NightShield update: {traveller} cancelled the previous alert for their trip to "
            f"{destination} and marked it as a false alarm."
        )
    return (
        f"NightShield urgent alert: {traveller} manually triggered an SOS alert during "
        f"their trip to {destination}. Please attempt to contact them directly."
    )
