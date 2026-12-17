"""Check-in lifecycle and scheduler processing service."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from src.domain.journey_state_machine import is_terminal_state, resolve_transition
from src.integrations.interfaces import ScheduledEventRequest, SchedulerAdapter
from src.models.checkin import (
    CheckIn,
    ConfirmCheckInRequest,
    CurrentCheckInSummary,
    ScheduledEventPayload,
)
from src.models.journey import Journey, JourneyEvent, JourneyResponse
from src.repositories.interfaces import CheckInRepository, JourneyRepository, UserRepository
from src.services.device_service import DeviceService
from src.services.notification_service import NotificationService
from src.shared.clock import Clock, SystemClock, format_utc_iso
from src.shared.errors import ConflictError, NotFoundError
from src.shared.logging import get_logger, log_event


def _parse_utc(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(UTC)


def make_schedule_name(prefix: str, journey_id: str, sequence: int, kind: str) -> str:
    """Build a deterministic, AWS-valid schedule name <= 64 chars."""
    short_jid = journey_id.replace("-", "")[:20]
    return f"{prefix}-{short_jid}-s{sequence}-{kind}"[:64]


class CheckInService:
    """Create check-ins, confirm responses, and process reminder/deadline events."""

    def __init__(
        self,
        *,
        journey_repository: JourneyRepository,
        checkin_repository: CheckInRepository,
        user_repository: UserRepository | None = None,
        scheduler: SchedulerAdapter | None = None,
        notification_service: NotificationService | None = None,
        device_service: DeviceService | None = None,
        on_overdue_callback: Callable[[Journey, datetime], None] | None = None,
        clock: Clock | None = None,
        schedule_prefix: str = "ns",
    ) -> None:
        self._journeys = journey_repository
        self._checkins = checkin_repository
        self._users = user_repository
        self._scheduler = scheduler
        self._notifications = notification_service
        self._devices = device_service
        self._on_overdue = on_overdue_callback
        self._clock = clock or SystemClock()
        self._schedule_prefix = schedule_prefix
        self._logger = get_logger(__name__)

    def get_reminder_lead_seconds(self, user_id: str) -> int:
        if self._users is None:
            return 120
        profile = self._users.get_by_id(user_id)
        if profile is None:
            return 120
        return profile.preferences.reminder_lead_seconds

    def build_checkin(
        self,
        *,
        journey_id: str,
        sequence: int,
        interval_seconds: int,
        journey_version: int,
        reminder_lead_seconds: int,
        now: datetime,
    ) -> CheckIn:
        now_iso = format_utc_iso(now)
        due_dt = now + timedelta(seconds=interval_seconds)
        reminder_dt = max(now, due_dt - timedelta(seconds=reminder_lead_seconds))
        checkin_id = f"{sequence:06d}_{uuid4()}"

        return CheckIn(
            journey_id=journey_id,
            checkin_id=checkin_id,
            sequence=sequence,
            status="PENDING",
            due_at=format_utc_iso(due_dt),
            reminder_at=format_utc_iso(reminder_dt),
            source="SYSTEM",
            scheduler_name=make_schedule_name(self._schedule_prefix, journey_id, sequence, "dl"),
            reminder_scheduler_name=make_schedule_name(
                self._schedule_prefix, journey_id, sequence, "rem"
            ),
            journey_version=journey_version,
            created_at=now_iso,
        )

    def schedule_checkin_timers(
        self,
        journey: Journey,
        checkin: CheckIn,
        *,
        now: datetime,
    ) -> None:
        """Schedule reminder and deadline timers best-effort."""
        if self._scheduler is None:
            return

        reminder_dt = _parse_utc(checkin.reminder_at)
        if reminder_dt > now and checkin.reminder_scheduler_name:
            try:
                self._scheduler.schedule_once(
                    ScheduledEventRequest(
                        schedule_name=checkin.reminder_scheduler_name,
                        scheduled_for_iso=checkin.reminder_at,
                        event_id=f"rem-{checkin.checkin_id}",
                        journey_id=journey.journey_id,
                        checkin_id=checkin.checkin_id,
                        expected_journey_version=journey.version,
                        event_type="CHECKIN_REMINDER",
                    )
                )
            except Exception:
                log_event(
                    self._logger,
                    logging.WARNING,
                    "scheduler.reminder_create_failed",
                    journey_id=journey.journey_id,
                    checkin_id=checkin.checkin_id,
                )

        try:
            self._scheduler.schedule_once(
                ScheduledEventRequest(
                    schedule_name=checkin.scheduler_name,
                    scheduled_for_iso=checkin.due_at,
                    event_id=f"dl-{checkin.checkin_id}",
                    journey_id=journey.journey_id,
                    checkin_id=checkin.checkin_id,
                    expected_journey_version=journey.version,
                    event_type="CHECKIN_DEADLINE",
                )
            )
        except Exception:
            log_event(
                self._logger,
                logging.WARNING,
                "scheduler.deadline_create_failed",
                journey_id=journey.journey_id,
                checkin_id=checkin.checkin_id,
            )

    def cleanup_checkin_schedules(self, checkin: CheckIn | None) -> None:
        """Best-effort schedule deletion; correctness never depends on this succeeding."""
        if self._scheduler is None or checkin is None:
            return
        for name in (checkin.reminder_scheduler_name, checkin.scheduler_name):
            if not name:
                continue
            try:
                self._scheduler.delete_schedule(name)
            except Exception:
                log_event(
                    self._logger,
                    logging.WARNING,
                    "scheduler.delete_failed",
                    journey_id=checkin.journey_id,
                    checkin_id=checkin.checkin_id,
                )

    def confirm_checkin(
        self,
        user_id: str,
        journey_id: str,
        request: ConfirmCheckInRequest | None = None,
    ) -> JourneyResponse:
        journey = self._journeys.get_by_id(journey_id)
        if journey is None or journey.user_id != user_id:
            raise NotFoundError("Journey not found.")

        target_checkin_id = (
            request.checkin_id if request and request.checkin_id else journey.current_checkin_id
        )
        if target_checkin_id is None:
            resolve_transition(journey.status, "checkin_confirmed")
            raise ConflictError("Journey has no active check-in to confirm.")

        current_checkin = self._checkins.get_by_id(journey_id, target_checkin_id)
        if current_checkin is None:
            raise NotFoundError("Check-in record not found.")

        # Idempotent replay: confirming an already-confirmed check-in returns current state.
        if current_checkin.status == "CONFIRMED":
            latest_summary = self._hydrate_summary(journey)
            return JourneyResponse.from_record(journey, current_checkin=latest_summary)

        if current_checkin.status not in ("PENDING", "MISSED"):
            raise ConflictError(
                f"Check-in cannot be confirmed from '{current_checkin.status}' state.",
                code="INVALID_STATE_TRANSITION",
            )

        next_status = resolve_transition(journey.status, "checkin_confirmed")
        now = self._clock.utc_now()
        now_iso = format_utc_iso(now)
        next_version = journey.version + 1
        lead_seconds = self.get_reminder_lead_seconds(user_id)

        confirmed_checkin = current_checkin.model_copy(
            update={
                "status": "CONFIRMED",
                "confirmed_at": now_iso,
                "source": "APP",
            }
        )
        next_checkin = self.build_checkin(
            journey_id=journey_id,
            sequence=current_checkin.sequence + 1,
            interval_seconds=journey.checkin_interval_seconds,
            journey_version=next_version,
            reminder_lead_seconds=lead_seconds,
            now=now,
        )
        updated_journey = journey.model_copy(
            update={
                "status": next_status,
                "escalation_level": 0,
                "current_checkin_id": next_checkin.checkin_id,
                "next_checkin_due_at": next_checkin.due_at,
                "version": next_version,
                "updated_at": now_iso,
            }
        )
        event = self._build_event(
            journey_id=journey_id,
            event_type="CHECKIN_CONFIRMED",
            actor_type="TRAVELLER",
            summary=f"Check-in #{current_checkin.sequence} confirmed.",
            metadata={
                "checkin_id": current_checkin.checkin_id,
                "sequence": current_checkin.sequence,
                "next_checkin_id": next_checkin.checkin_id,
                "version": next_version,
            },
            occurred_at=now_iso,
        )

        saved = self._journeys.transition_journey(
            journey_id=journey_id,
            expected_version=journey.version,
            expected_status=journey.status,
            updated_journey=updated_journey,
            event=event,
            expected_checkin_id=current_checkin.checkin_id,
            expected_checkin_status=current_checkin.status,
            updated_checkin=confirmed_checkin,
            new_checkin=next_checkin,
        )
        self.cleanup_checkin_schedules(current_checkin)
        self.schedule_checkin_timers(saved, next_checkin, now=now)
        if journey.status == "ESCALATING" and self._notifications is not None:
            self._notifications.queue_for_verified_contacts(
                saved,
                event_id=event.event_id,
                template_key="ESCALATION_FOLLOWUP_OKAY",
            )
        return JourneyResponse.from_record(
            saved,
            current_checkin=CurrentCheckInSummary.from_record(next_checkin),
        )

    def process_reminder_event(self, payload: ScheduledEventPayload) -> dict[str, Any]:
        journey = self._journeys.get_by_id(payload.journey_id)
        if not self._is_matching_pending_event(journey, payload):
            return {"processed": False, "stale_ignored": True, "reason": "stale_or_terminal"}

        assert journey is not None
        now_iso = self._clock.utc_now_iso()
        event = self._build_event(
            journey_id=journey.journey_id,
            event_type="CHECKIN_REMINDER_DUE",
            actor_type="SCHEDULER",
            summary="Check-in reminder window reached.",
            metadata={
                "checkin_id": payload.checkin_id,
                "expected_journey_version": payload.expected_journey_version,
                "scheduler_event_id": payload.event_id,
            },
            occurred_at=now_iso,
        )
        self._journeys.append_event(event)
        if self._devices is not None:
            self._devices.notify_user_devices(
                journey.user_id,
                title="NightShield Check-In Reminder",
                body=f"Check-in coming due for your trip to {journey.destination_label}.",
                data={
                    "type": "CHECKIN_REMINDER",
                    "journey_id": journey.journey_id,
                    "checkin_id": payload.checkin_id,
                },
            )
        return {"processed": True, "stale_ignored": False}

    def process_deadline_event(self, payload: ScheduledEventPayload) -> dict[str, Any]:
        journey = self._journeys.get_by_id(payload.journey_id)
        if not self._is_matching_pending_event(journey, payload):
            return {"processed": False, "stale_ignored": True, "reason": "stale_or_terminal"}

        assert journey is not None
        checkin = self._checkins.get_by_id(payload.journey_id, payload.checkin_id)
        if checkin is None or checkin.status != "PENDING":
            return {"processed": False, "stale_ignored": True, "reason": "checkin_not_pending"}

        now = self._clock.utc_now()
        due_dt = _parse_utc(checkin.due_at)
        if now < due_dt:
            return {"processed": False, "stale_ignored": True, "reason": "early_trigger"}

        try:
            next_status = resolve_transition(journey.status, "deadline_missed")
        except ConflictError:
            return {"processed": False, "stale_ignored": True, "reason": "invalid_state"}

        now_iso = format_utc_iso(now)
        next_version = journey.version + 1
        missed_checkin = checkin.model_copy(update={"status": "MISSED"})
        updated_journey = journey.model_copy(
            update={
                "status": next_status,
                "version": next_version,
                "updated_at": now_iso,
            }
        )
        event = self._build_event(
            journey_id=journey.journey_id,
            event_type="CHECKIN_MISSED",
            actor_type="SCHEDULER",
            summary=f"Check-in #{checkin.sequence} deadline missed; journey marked OVERDUE.",
            metadata={
                "checkin_id": checkin.checkin_id,
                "sequence": checkin.sequence,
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
                expected_checkin_id=checkin.checkin_id,
                expected_checkin_status="PENDING",
                updated_checkin=missed_checkin,
            )
        except ConflictError:
            return {"processed": False, "stale_ignored": True, "reason": "concurrent_update"}

        if self._on_overdue is not None:
            self._on_overdue(saved, now)
        if self._devices is not None:
            self._devices.notify_user_devices(
                saved.user_id,
                title="NightShield Check-In Overdue",
                body=(
                    f"You missed a check-in for your trip to {saved.destination_label}. "
                    "Please check in or mark safe arrival."
                ),
                data={
                    "type": "JOURNEY_OVERDUE",
                    "journey_id": saved.journey_id,
                    "checkin_id": checkin.checkin_id,
                },
            )

        return {
            "processed": True,
            "stale_ignored": False,
            "journey_status": next_status,
            "version": next_version,
        }

    def _is_matching_pending_event(
        self,
        journey: Journey | None,
        payload: ScheduledEventPayload,
    ) -> bool:
        if journey is None or is_terminal_state(journey.status):
            return False
        if journey.version != payload.expected_journey_version:
            return False
        if journey.current_checkin_id != payload.checkin_id:
            return False
        checkin = self._checkins.get_by_id(payload.journey_id, payload.checkin_id)
        return checkin is not None and checkin.status == "PENDING"

    def _hydrate_summary(self, journey: Journey) -> CurrentCheckInSummary | None:
        if not journey.current_checkin_id:
            return None
        record = self._checkins.get_by_id(journey.journey_id, journey.current_checkin_id)
        return CurrentCheckInSummary.from_record(record) if record else None

    @staticmethod
    def _build_event(
        *,
        journey_id: str,
        event_type: str,
        actor_type: str,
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
            actor_type=actor_type,
            summary=summary,
            metadata=metadata,
            occurred_at=occurred_at,
        )
