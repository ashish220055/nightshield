"""Unit tests for JourneyService.trigger_sos and false-alarm cancellation flow."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
    MockSchedulerAdapter,
)
from src.models.checkin import ScheduledEventPayload
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.journey import CancelJourneyRequest, CreateJourneyRequest, TriggerSosRequest
from src.repositories.memory_checkin_repository import InMemoryCheckInRepository
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_outbox_repository import InMemoryNotificationOutboxRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.checkin_service import CheckInService
from src.services.contact_service import ContactService
from src.services.journey_service import JourneyService
from src.services.notification_service import NotificationService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock
from src.shared.errors import ConflictError, NotFoundError, ValidationAppError


def _setup(
    *,
    start_immediately: bool = True,
) -> tuple[
    JourneyService,
    CheckInService,
    NotificationService,
    MockOutboxQueueAdapter,
    MockNotificationProvider,
    InMemoryUserRepository,
    FrozenClock,
    AuthenticatedUser,
    str,
]:
    clock = FrozenClock(datetime(2026, 12, 17, 21, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    checkin_repo = InMemoryCheckInRepository(journey_repository=journey_repo)
    outbox_repo = InMemoryNotificationOutboxRepository()
    scheduler = MockSchedulerAdapter()
    queue = MockOutboxQueueAdapter()
    provider = MockNotificationProvider()

    contact_service = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    user = AuthenticatedUser(user_id="user-1", email="asha@example.com", display_name="Asha")
    contact = contact_service.create_contact(
        user.user_id,
        CreateContactRequest(
            name="Priya", email="priya@example.com", notification_channels=["EMAIL"]
        ),
    )
    contact_service.verify_contact(
        user.user_id,
        contact.contact_id,
        VerifyContactRequest(code="123456"),
    )

    notification_service = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=queue,
        provider=provider,
        clock=clock,
    )
    checkin_service = CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        scheduler=scheduler,
        notification_service=notification_service,
        clock=clock,
    )
    journey_service = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        checkin_repository=checkin_repo,
        checkin_service=checkin_service,
        notification_service=notification_service,
        clock=clock,
    )
    created = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            origin_label="Office",
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact.contact_id],
            location_sharing_enabled=False,
            start_immediately=start_immediately,
        ),
    )
    return (
        journey_service,
        checkin_service,
        notification_service,
        queue,
        provider,
        user_repo,
        clock,
        user,
        created.journey_id,
    )


def test_trigger_sos_requires_explicit_confirmation() -> None:
    with pytest.raises(ValidationError):
        TriggerSosRequest(confirmed=False)

    journey_service, _, _, _, _, _, _, user, journey_id = _setup()
    unconfirmed = TriggerSosRequest.model_construct(confirmed=False, note=None)
    with pytest.raises(ValidationAppError):
        journey_service.trigger_sos(user.user_id, journey_id, unconfirmed)


def test_trigger_sos_transitions_active_journey_queues_alert_and_supports_false_alarm_cancel() -> (
    None
):
    (
        journey_service,
        _,
        notification_service,
        queue,
        provider,
        user_repo,
        _,
        user,
        journey_id,
    ) = _setup()

    escalated = journey_service.trigger_sos(
        user.user_id,
        journey_id,
        TriggerSosRequest(confirmed=True, note="Need immediate phone check"),
    )
    assert escalated.status == "ESCALATING"
    assert escalated.escalation_level == 1
    assert escalated.version == 2
    assert escalated.next_checkin_due_at is None
    assert escalated.current_checkin is not None
    assert escalated.current_checkin.status == "CANCELLED"

    # Active guard stays held until resolved.
    profile = user_repo.get_by_id(user.user_id)
    assert profile is not None
    assert profile.active_journey_id == journey_id

    # Immediate SOS_ALERT queued and dispatched without touching real SMS.
    assert len(queue.queued_items) == 1
    notif_id, _ = queue.queued_items.pop(0)
    notification_service.dispatch_notification(notif_id)
    assert len(provider.sent_requests) == 1
    assert provider.sent_requests[0].template_key == "SOS_ALERT"
    assert "manually triggered an SOS alert" in provider.sent_requests[0].message_text

    # Audit event logs SOS trigger without raw note leakage.
    events = journey_service.list_journey_events(user.user_id, journey_id)
    assert any(item.event_type == "SOS_TRIGGERED" for item in events)
    sos_evt = next(item for item in events if item.event_type == "SOS_TRIGGERED")
    assert sos_evt.metadata.get("has_note") is True
    assert "Need immediate phone check" not in str(sos_evt.metadata)

    # Duplicate SOS from ESCALATING state fails transition guard cleanly.
    with pytest.raises(ConflictError) as exc:
        journey_service.trigger_sos(user.user_id, journey_id, TriggerSosRequest(confirmed=True))
    assert exc.value.code == "INVALID_STATE_TRANSITION"

    # False-alarm cancellation clears active guard and sends follow-up resolution notice.
    cancelled = journey_service.cancel_journey(
        user.user_id,
        journey_id,
        CancelJourneyRequest(reason="False alarm - safely reached friend"),
    )
    assert cancelled.status == "CANCELLED"
    profile_after = user_repo.get_by_id(user.user_id)
    assert profile_after is not None
    assert profile_after.active_journey_id is None

    assert len(queue.queued_items) == 1
    followup_id, _ = queue.queued_items.pop(0)
    notification_service.dispatch_notification(followup_id)
    assert provider.sent_requests[-1].template_key == "ESCALATION_FALSE_ALARM"
    assert "false alarm" in provider.sent_requests[-1].message_text.lower()


def test_trigger_sos_allowed_from_overdue_and_blocked_from_draft_or_terminal() -> None:
    journey_service, checkin_service, _, _, _, _, clock, user, journey_id = _setup()
    current = journey_service.get_journey(user.user_id, journey_id).current_checkin
    assert current is not None

    clock.advance(905)
    deadline_res = checkin_service.process_deadline_event(
        ScheduledEventPayload(
            event_id="evt-deadline-1",
            journey_id=journey_id,
            checkin_id=current.checkin_id,
            expected_journey_version=1,
            event_type="CHECKIN_DEADLINE",
            scheduled_for=current.due_at,
        )
    )
    assert deadline_res["journey_status"] == "OVERDUE"

    escalated = journey_service.trigger_sos(
        user.user_id, journey_id, TriggerSosRequest(confirmed=True)
    )
    assert escalated.status == "ESCALATING"

    # Safe arrival clears journey; terminal journeys cannot trigger SOS.
    journey_service.mark_safe_arrival(user.user_id, journey_id)
    with pytest.raises(ConflictError):
        journey_service.trigger_sos(user.user_id, journey_id, TriggerSosRequest(confirmed=True))

    # Draft journeys and non-owners are rejected.
    draft_svc, _, _, _, _, _, _, draft_user, draft_id = _setup(start_immediately=False)
    with pytest.raises(ConflictError):
        draft_svc.trigger_sos(draft_user.user_id, draft_id, TriggerSosRequest(confirmed=True))
    with pytest.raises(NotFoundError):
        draft_svc.trigger_sos("other-user", draft_id, TriggerSosRequest(confirmed=True))
