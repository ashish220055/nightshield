"""Unit tests for approved non-alarmist notification templates."""

from __future__ import annotations

from src.domain.notification_templates import render_notification_message


def test_missed_checkin_template_is_non_alarmist() -> None:
    text = render_notification_message(
        "ESCALATION_MISSED_CHECKIN",
        {
            "traveller_name": "Asha",
            "destination_label": "Home - Indiranagar",
            "escalation_level": 1,
        },
    )

    assert "Asha" in text
    assert "Home - Indiranagar" in text
    assert "missed a scheduled check-in" in text
    assert "not confirmed proof of an emergency" in text
    assert "police" not in text.lower()


def test_followup_and_false_alarm_templates_render_clearly() -> None:
    ok_text = render_notification_message(
        "ESCALATION_FOLLOWUP_OKAY",
        {"traveller_name": "Asha", "destination_label": "Home"},
    )
    assert "checked in or confirmed safe arrival" in ok_text

    false_alarm = render_notification_message(
        "ESCALATION_FALSE_ALARM",
        {"traveller_name": "Asha", "destination_label": "Home"},
    )
    assert "false alarm" in false_alarm
