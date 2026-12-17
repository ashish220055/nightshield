"""Escalation policy execution and scheduler orchestration."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from src.domain.escalation_policy import EscalationPolicy
from src.domain.journey_state_machine import JourneyAction, is_terminal_state, resolve_transition
from src.integrations.interfaces import ScheduledEventRequest, SchedulerAdapter
from src.models.checkin import ScheduledEventPayload
from src.models.journey import Journey, JourneyEvent
from src.repositories.interfaces import JourneyRepository
from src.services.checkin_service import make_schedule_name
from src.services.device_service import DeviceService
from src.services.notification_service import NotificationService
from src.shared.clock import Clock, SystemClock, format_utc_iso
from src.shared.errors import ConflictError
from src.shared.logging import get_logger, log_event


def _parse_utc(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(UTC)


class EscalationService:
    """Schedule and process staged safety escalations after missed check-ins."""

    def __init__(
        self,
        *,
        journey_repository: JourneyRepository,
        notification_service: NotificationService,
        device_service: DeviceService | None = None,
        scheduler: SchedulerAdapter | None = None,
        clock: Clock | None = None,
        policy: EscalationPolicy | None = None,
        schedule_prefix: str = "ns",
    ) -> None:
        self._journeys = journey_repository
        self._notifications = notification_service
        self._devices = device_service
        self._scheduler = scheduler
        self._clock = clock or SystemClock()
        self._policy = policy or EscalationPolicy()
        self._schedule_prefix = schedule_prefix
        self._logger = get_logger(__name__)

    def schedule_escalation_step(
        self,
        journey: Journey,
        *,
        delay_seconds: int,
        now: datetime,
    ) -> None:
        """Best-effort schedule of the next escalation evaluation."""
        if self._scheduler is None:
            return

        next_level = journey.escalation_level + 1
        scheduled_dt = now + timedelta(seconds=delay_seconds)
        scheduled_iso = format_utc_iso(scheduled_dt)
        schedule_name = make_schedule_name(
            self._schedule_prefix,
            journey.journey_id,
            journey.version,
            f"esc{next_level}",
        )
        try:
            self._scheduler.schedule_once(
                ScheduledEventRequest(
                    schedule_name=schedule_name,
                    scheduled_for_iso=scheduled_iso,
                    event_id=f"esc-{journey.journey_id}-v{journey.version}-l{next_level}",
                    journey_id=journey.journey_id,
                    checkin_id=journey.current_checkin_id or "escalation",
                    expected_journey_version=journey.version,
                    event_type="ESCALATION_STEP",
                )
            )
        except Exception:
            log_event(
                self._logger,
                logging.WARNING,
                "escalation.schedule_failed",
                journey_id=journey.journey_id,
                version=journey.version,
            )

    def process_escalation_event(self, payload: ScheduledEventPayload) -> dict[str, Any]:
        journey = self._journeys.get_by_id(payload.journey_id)
        if journey is None or is_terminal_state(journey.status) or journey.status == "DRAFT":
            return {"processed": False, "stale_ignored": True, "reason": "stale_or_terminal"}

        if journey.version != payload.expected_journey_version:
            return {"processed": False, "stale_ignored": True, "reason": "version_mismatch"}

        if journey.status not in ("OVERDUE", "ESCALATING"):
            return {"processed": False, "stale_ignored": True, "reason": "not_overdue"}

        now = self._clock.utc_now()
        if now < _parse_utc(payload.scheduled_for):
            return {"processed": False, "stale_ignored": True, "reason": "early_trigger"}

        now_iso = format_utc_iso(now)

        if (
            journey.status == "ESCALATING"
            and journey.escalation_level >= self._policy.max_escalation_level
        ):
            return self._expire_journey(journey, now_iso=now_iso)

        action: JourneyAction = "escalate" if journey.status == "OVERDUE" else "escalation_step"
        try:
            next_status = resolve_transition(journey.status, action)
        except ConflictError:
            return {"processed": False, "stale_ignored": True, "reason": "invalid_state"}

        next_level = journey.escalation_level + 1
        next_version = journey.version + 1
        event_type = "ESCALATION_TRIGGERED" if journey.status == "OVERDUE" else "ESCALATION_STEP"
        updated_journey = journey.model_copy(
            update={
                "status": next_status,
                "escalation_level": next_level,
                "version": next_version,
                "updated_at": now_iso,
            }
        )
        event = self._build_event(
            journey_id=journey.journey_id,
            event_type=event_type,
            summary=(
                f"Missed check-in escalation stage {next_level} initiated; "
                "notifying verified trusted contacts."
            ),
            metadata={
                "escalation_level": next_level,
                "scheduler_event_id": payload.event_id,
                "version": next_version,
            },
            occurred_at=now_iso,
        )

        try:
            saved = self._journeys.transition_journey(
                journey_id=journey.journey_id,
                expected_version=journey.version,
                expected_status=journey.status,
                updated_journey=updated_journey,
                event=event,
            )
        except ConflictError:
            return {"processed": False, "stale_ignored": True, "reason": "concurrent_update"}

        queued_ids = self._notifications.queue_for_verified_contacts(
            saved,
            event_id=payload.event_id,
            template_key="ESCALATION_MISSED_CHECKIN",
            payload_extra={"escalation_level": next_level},
        )
        self.schedule_escalation_step(
            saved,
            delay_seconds=self._policy.step_interval_seconds,
            now=now,
        )
        if self._devices is not None:
            self._devices.notify_user_devices(
                saved.user_id,
                title="NightShield Escalation Started",
                body=(
                    f"Verified contacts were sent stage {next_level} check-in notice for "
                    f"{saved.destination_label}."
                ),
                data={
                    "type": "ESCALATION_STARTED",
                    "journey_id": saved.journey_id,
                    "escalation_level": str(next_level),
                },
            )

        return {
            "processed": True,
            "stale_ignored": False,
            "journey_status": saved.status,
            "escalation_level": saved.escalation_level,
            "notifications_queued": len(queued_ids),
        }

    def _expire_journey(self, journey: Journey, *, now_iso: str) -> dict[str, Any]:
        next_status = resolve_transition(journey.status, "expire")
        next_version = journey.version + 1
        updated_journey = journey.model_copy(
            update={
                "status": next_status,
                "next_checkin_due_at": None,
                "version": next_version,
                "updated_at": now_iso,
            }
        )
        event = self._build_event(
            journey_id=journey.journey_id,
            event_type="JOURNEY_EXPIRED",
            summary="Maximum escalation stages completed; journey expired.",
            metadata={"escalation_level": journey.escalation_level, "version": next_version},
            occurred_at=now_iso,
        )
        try:
            self._journeys.transition_journey(
                journey_id=journey.journey_id,
                expected_version=journey.version,
                expected_status=journey.status,
                updated_journey=updated_journey,
                event=event,
                release_active_guard=True,
            )
        except ConflictError:
            return {"processed": False, "stale_ignored": True, "reason": "concurrent_update"}

        return {
            "processed": True,
            "stale_ignored": False,
            "journey_status": next_status,
            "escalation_level": journey.escalation_level,
            "notifications_queued": 0,
        }

    @staticmethod
    def _build_event(
        *,
        journey_id: str,
        event_type: str,
        summary: str,
        metadata: dict[str, Any],
        occurred_at: str,
    ) -> JourneyEvent:
        event_id = str(uuid4())
        return JourneyEvent(
            journey_id=journey_id,
            occurred_at_event_id=f"{occurred_at}#{event_id}",
            event_id=event_id,
            event_type=event_type,
            actor_type="SCHEDULER",
            summary=summary,
            metadata=metadata,
            occurred_at=occurred_at,
        )
