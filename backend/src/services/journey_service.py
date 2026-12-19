"""Application service for journey creation, state transitions, and history."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from src.domain.journey_state_machine import (
    JourneyAction,
    is_active_guarded_state,
    is_terminal_state,
    resolve_transition,
)
from src.domain.notification_templates import TemplateKey
from src.models.checkin import CheckIn, CurrentCheckInSummary
from src.models.journey import (
    CancelJourneyRequest,
    CreateJourneyRequest,
    Journey,
    JourneyEvent,
    JourneyEventResponse,
    JourneyListResponse,
    JourneyResponse,
    TriggerSosRequest,
)
from src.models.user import UserProfile
from src.repositories.interfaces import (
    CheckInRepository,
    ContactRepository,
    JourneyRepository,
    UserRepository,
)
from src.services.checkin_service import CheckInService
from src.services.notification_service import NotificationService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import Clock, SystemClock, format_utc_iso
from src.shared.errors import ConflictError, NotFoundError, ValidationAppError


class JourneyService:
    """Orchestrate journey lifecycle rules, ownership checks, and audit events."""

    def __init__(
        self,
        *,
        journey_repository: JourneyRepository,
        user_repository: UserRepository,
        contact_repository: ContactRepository,
        checkin_repository: CheckInRepository | None = None,
        checkin_service: CheckInService | None = None,
        notification_service: NotificationService | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._journeys = journey_repository
        self._users = user_repository
        self._contacts = contact_repository
        self._checkins = checkin_repository
        self._clock = clock or SystemClock()
        self._checkin_service = checkin_service
        self._notifications = notification_service

    def create_journey(
        self,
        auth_user: AuthenticatedUser,
        request: CreateJourneyRequest,
    ) -> JourneyResponse:
        now = self._clock.utc_now()
        now_iso = format_utc_iso(now)

        if request.expected_arrival_at <= now:
            raise ValidationAppError("expected_arrival_at must be in the future.")

        self._ensure_user_profile(auth_user, now_iso)
        self._validate_verified_contacts(auth_user.user_id, request.contact_ids)

        journey_id = str(uuid4())
        is_active = request.start_immediately

        initial_checkin: CheckIn | None = None
        if is_active and self._checkin_service is not None:
            lead_seconds = self._checkin_service.get_reminder_lead_seconds(auth_user.user_id)
            initial_checkin = self._checkin_service.build_checkin(
                journey_id=journey_id,
                sequence=1,
                interval_seconds=request.checkin_interval_seconds,
                journey_version=1,
                reminder_lead_seconds=lead_seconds,
                now=now,
            )

        next_due_iso = (
            initial_checkin.due_at
            if initial_checkin is not None
            else (format_utc_iso(now.replace(microsecond=0)) if False else None)
        )
        if is_active and next_due_iso is None:
            from datetime import timedelta

            next_due_iso = format_utc_iso(now + timedelta(seconds=request.checkin_interval_seconds))

        journey = Journey(
            journey_id=journey_id,
            user_id=auth_user.user_id,
            status="ACTIVE" if is_active else "DRAFT",
            origin_label=request.origin_label,
            destination_label=request.destination_label,
            started_at=now_iso if is_active else None,
            expected_arrival_at=format_utc_iso(request.expected_arrival_at),
            checkin_interval_seconds=request.checkin_interval_seconds,
            grace_period_seconds=request.grace_period_seconds,
            next_checkin_due_at=next_due_iso,
            current_checkin_id=initial_checkin.checkin_id if initial_checkin else None,
            escalation_level=0,
            contact_ids=request.contact_ids,
            location_sharing_enabled=request.location_sharing_enabled,
            version=1,
            created_at=now_iso,
            updated_at=now_iso,
        )
        event = self._build_event(
            journey_id=journey_id,
            event_type="JOURNEY_STARTED" if is_active else "JOURNEY_CREATED",
            actor_type="TRAVELLER",
            summary=("Journey created and started." if is_active else "Draft journey created."),
            metadata={"status": journey.status, "version": 1},
            occurred_at=now_iso,
        )
        created = self._journeys.create_journey(
            journey,
            event=event,
            acquire_active_guard=is_active,
            checkin=initial_checkin,
        )
        if is_active and initial_checkin is not None and self._checkin_service is not None:
            self._checkin_service.schedule_checkin_timers(created, initial_checkin, now=now)

        summary = (
            CurrentCheckInSummary.from_record(initial_checkin)
            if initial_checkin is not None
            else None
        )
        return JourneyResponse.from_record(created, current_checkin=summary)

    def list_journeys(
        self,
        user_id: str,
        *,
        limit: int = 20,
        next_token: str | None = None,
    ) -> JourneyListResponse:
        bounded_limit = max(1, min(limit, 50))
        items, cursor = self._journeys.list_by_user(
            user_id,
            limit=bounded_limit,
            next_token=next_token,
        )
        return JourneyListResponse(
            items=[self._to_response(item) for item in items],
            next_token=cursor,
        )

    def get_journey(self, user_id: str, journey_id: str) -> JourneyResponse:
        journey = self._load_owned_journey(user_id, journey_id)
        return self._to_response(journey)

    def list_journey_events(self, user_id: str, journey_id: str) -> list[JourneyEventResponse]:
        self._load_owned_journey(user_id, journey_id)
        events = self._journeys.list_events(journey_id)
        return [JourneyEventResponse.from_record(item) for item in events]

    def start_journey(self, user_id: str, journey_id: str) -> JourneyResponse:
        journey = self._load_owned_journey(user_id, journey_id)
        next_status = resolve_transition(journey.status, "start")

        now = self._clock.utc_now()
        now_iso = format_utc_iso(now)
        next_version = journey.version + 1

        initial_checkin: CheckIn | None = None
        if self._checkin_service is not None:
            lead_seconds = self._checkin_service.get_reminder_lead_seconds(user_id)
            initial_checkin = self._checkin_service.build_checkin(
                journey_id=journey_id,
                sequence=1,
                interval_seconds=journey.checkin_interval_seconds,
                journey_version=next_version,
                reminder_lead_seconds=lead_seconds,
                now=now,
            )
            next_due_iso = initial_checkin.due_at
        else:
            from datetime import timedelta

            next_due_iso = format_utc_iso(now + timedelta(seconds=journey.checkin_interval_seconds))

        updated = journey.model_copy(
            update={
                "status": next_status,
                "started_at": now_iso,
                "next_checkin_due_at": next_due_iso,
                "current_checkin_id": (
                    initial_checkin.checkin_id if initial_checkin else journey.current_checkin_id
                ),
                "version": next_version,
                "updated_at": now_iso,
            }
        )
        event = self._build_event(
            journey_id=journey_id,
            event_type="JOURNEY_STARTED",
            actor_type="TRAVELLER",
            summary="Journey started.",
            metadata={"status": next_status, "version": next_version},
            occurred_at=now_iso,
        )
        saved = self._journeys.transition_journey(
            journey_id=journey_id,
            expected_version=journey.version,
            expected_status=journey.status,
            updated_journey=updated,
            event=event,
            acquire_active_guard=True,
            new_checkin=initial_checkin,
        )
        if initial_checkin is not None and self._checkin_service is not None:
            self._checkin_service.schedule_checkin_timers(saved, initial_checkin, now=now)
        summary = (
            CurrentCheckInSummary.from_record(initial_checkin)
            if initial_checkin is not None
            else None
        )
        return JourneyResponse.from_record(saved, current_checkin=summary)

    def mark_safe_arrival(self, user_id: str, journey_id: str) -> JourneyResponse:
        return self._complete_journey(
            user_id=user_id,
            journey_id=journey_id,
            action="safe_arrival",
            event_type="SAFE_ARRIVAL",
            summary="Traveller marked safe arrival.",
            metadata={},
        )

    def cancel_journey(
        self,
        user_id: str,
        journey_id: str,
        request: CancelJourneyRequest | None = None,
    ) -> JourneyResponse:
        reason = request.reason if request else None
        metadata: dict[str, Any] = {"has_reason": bool(reason)}
        if reason:
            metadata["reason"] = reason
        return self._complete_journey(
            user_id=user_id,
            journey_id=journey_id,
            action="cancel",
            event_type="JOURNEY_CANCELLED",
            summary="Journey cancelled by traveller.",
            metadata=metadata,
        )

    def trigger_sos(
        self,
        user_id: str,
        journey_id: str,
        request: TriggerSosRequest,
    ) -> JourneyResponse:
        if not request.confirmed:
            raise ValidationAppError("Explicit SOS confirmation is required.")

        journey = self._load_owned_journey(user_id, journey_id)
        next_status = resolve_transition(journey.status, "sos")
        now_iso = self._clock.utc_now_iso()
        next_version = journey.version + 1
        next_level = max(journey.escalation_level, 1)

        pending_checkin, cancelled_checkin = self._prepare_pending_checkin_cancellation(journey)
        updated = journey.model_copy(
            update={
                "status": next_status,
                "escalation_level": next_level,
                "next_checkin_due_at": None,
                "version": next_version,
                "updated_at": now_iso,
            }
        )
        metadata: dict[str, Any] = {
            "status": next_status,
            "escalation_level": next_level,
            "version": next_version,
            "has_note": bool(request.note),
        }
        event = self._build_event(
            journey_id=journey_id,
            event_type="SOS_TRIGGERED",
            actor_type="TRAVELLER",
            summary="Traveller manually triggered SOS alert for verified contacts.",
            metadata=metadata,
            occurred_at=now_iso,
        )
        saved = self._journeys.transition_journey(
            journey_id=journey_id,
            expected_version=journey.version,
            expected_status=journey.status,
            updated_journey=updated,
            event=event,
            release_active_guard=False,
            expected_checkin_id=pending_checkin.checkin_id if pending_checkin else None,
            expected_checkin_status="PENDING" if pending_checkin else None,
            updated_checkin=cancelled_checkin,
        )
        if pending_checkin is not None and self._checkin_service is not None:
            self._checkin_service.cleanup_checkin_schedules(pending_checkin)
        if self._notifications is not None:
            self._notifications.queue_for_verified_contacts(
                saved,
                event_id=event.event_id,
                template_key="SOS_ALERT",
                payload_extra={"escalation_level": next_level},
            )

        summary_obj = (
            CurrentCheckInSummary.from_record(cancelled_checkin)
            if cancelled_checkin is not None
            else self._hydrate_checkin_summary(saved)
        )
        return JourneyResponse.from_record(saved, current_checkin=summary_obj)

    def update_location_consent(
        self,
        user_id: str,
        journey_id: str,
        *,
        enabled: bool,
    ) -> JourneyResponse:
        journey = self._load_owned_journey(user_id, journey_id)
        if is_terminal_state(journey.status):
            raise ConflictError(
                "Cannot change location consent for a completed journey.",
                code="INVALID_STATE_TRANSITION",
            )
        if journey.location_sharing_enabled == enabled:
            return self._to_response(journey)

        now_iso = self._clock.utc_now_iso()
        # Preserve lifecycle version on privacy-consent toggles so active EventBridge
        # reminder, deadline, and escalation schedules stay valid for the current check-in.
        updated = journey.model_copy(
            update={
                "location_sharing_enabled": enabled,
                "updated_at": now_iso,
            }
        )
        event = self._build_event(
            journey_id=journey_id,
            event_type="LOCATION_CONSENT_UPDATED",
            actor_type="TRAVELLER",
            summary=(
                "Location sharing consent enabled."
                if enabled
                else "Location sharing consent revoked."
            ),
            metadata={"enabled": enabled, "version": journey.version},
            occurred_at=now_iso,
        )
        saved = self._journeys.transition_journey(
            journey_id=journey_id,
            expected_version=journey.version,
            expected_status=journey.status,
            updated_journey=updated,
            event=event,
        )
        return self._to_response(saved)

    def _complete_journey(
        self,
        *,
        user_id: str,
        journey_id: str,
        action: JourneyAction,
        event_type: str,
        summary: str,
        metadata: dict[str, Any],
    ) -> JourneyResponse:
        journey = self._load_owned_journey(user_id, journey_id)
        next_status = resolve_transition(journey.status, action)
        now_iso = self._clock.utc_now_iso()
        next_version = journey.version + 1

        pending_checkin, cancelled_checkin = self._prepare_pending_checkin_cancellation(journey)

        updates: dict[str, Any] = {
            "status": next_status,
            "next_checkin_due_at": None,
            "version": next_version,
            "updated_at": now_iso,
        }
        if next_status == "SAFE":
            updates["completed_at"] = now_iso
        elif next_status == "CANCELLED":
            updates["cancelled_at"] = now_iso

        updated = journey.model_copy(update=updates)
        event_metadata = {**metadata, "status": next_status, "version": next_version}
        event = self._build_event(
            journey_id=journey_id,
            event_type=event_type,
            actor_type="TRAVELLER",
            summary=summary,
            metadata=event_metadata,
            occurred_at=now_iso,
        )
        saved = self._journeys.transition_journey(
            journey_id=journey_id,
            expected_version=journey.version,
            expected_status=journey.status,
            updated_journey=updated,
            event=event,
            release_active_guard=is_active_guarded_state(journey.status),
            expected_checkin_id=pending_checkin.checkin_id if pending_checkin else None,
            expected_checkin_status="PENDING" if pending_checkin else None,
            updated_checkin=cancelled_checkin,
        )
        if pending_checkin is not None and self._checkin_service is not None:
            self._checkin_service.cleanup_checkin_schedules(pending_checkin)
        if journey.status == "ESCALATING" and self._notifications is not None:
            template_key: TemplateKey = (
                "ESCALATION_FALSE_ALARM" if action == "cancel" else "ESCALATION_FOLLOWUP_OKAY"
            )
            self._notifications.queue_for_verified_contacts(
                saved,
                event_id=event.event_id,
                template_key=template_key,
            )

        summary_obj = (
            CurrentCheckInSummary.from_record(cancelled_checkin)
            if cancelled_checkin is not None
            else self._hydrate_checkin_summary(saved)
        )
        return JourneyResponse.from_record(saved, current_checkin=summary_obj)

    def _prepare_pending_checkin_cancellation(
        self,
        journey: Journey,
    ) -> tuple[CheckIn | None, CheckIn | None]:
        if not journey.current_checkin_id or self._checkins is None:
            return None, None
        loaded_checkin = self._checkins.get_by_id(journey.journey_id, journey.current_checkin_id)
        if loaded_checkin is None or loaded_checkin.status != "PENDING":
            return None, None
        return loaded_checkin, loaded_checkin.model_copy(update={"status": "CANCELLED"})

    def _to_response(self, journey: Journey) -> JourneyResponse:
        return JourneyResponse.from_record(
            journey,
            current_checkin=self._hydrate_checkin_summary(journey),
        )

    def _hydrate_checkin_summary(self, journey: Journey) -> CurrentCheckInSummary | None:
        if not journey.current_checkin_id or self._checkins is None:
            return None
        record = self._checkins.get_by_id(journey.journey_id, journey.current_checkin_id)
        return CurrentCheckInSummary.from_record(record) if record else None

    def _load_owned_journey(self, user_id: str, journey_id: str) -> Journey:
        journey = self._journeys.get_by_id(journey_id)
        if journey is None or journey.user_id != user_id:
            raise NotFoundError("Journey not found.")
        return journey

    def _ensure_user_profile(self, auth_user: AuthenticatedUser, now_iso: str) -> None:
        if self._users.get_by_id(auth_user.user_id) is not None:
            return
        display_name = auth_user.display_name or (
            auth_user.email.partition("@")[0] if auth_user.email else "Traveller"
        )
        self._users.create_if_absent(
            UserProfile(
                user_id=auth_user.user_id,
                display_name=display_name[:100] or "Traveller",
                email=auth_user.email,
                created_at=now_iso,
                updated_at=now_iso,
            )
        )

    def _validate_verified_contacts(self, user_id: str, contact_ids: list[str]) -> None:
        owned_contacts = {c.contact_id: c for c in self._contacts.list_by_user(user_id)}
        for contact_id in contact_ids:
            contact = owned_contacts.get(contact_id)
            if contact is None:
                raise ValidationAppError("One or more selected trusted contacts do not exist.")
            if contact.verification_status != "VERIFIED":
                raise ConflictError(
                    "Only verified trusted contacts can be assigned to a journey.",
                    code="UNVERIFIED_CONTACT",
                )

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
