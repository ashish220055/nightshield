"""Unit tests for EscalationService staged progression, stale protection, and expiry."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.domain.escalation_policy import EscalationPolicy
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
    MockSchedulerAdapter,
)
from src.models.checkin import ScheduledEventPayload
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.journey import CreateJourneyRequest
from src.repositories.memory_checkin_repository import InMemoryCheckInRepository
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_outbox_repository import InMemoryNotificationOutboxRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.checkin_service import CheckInService
from src.services.contact_service import ContactService
from src.services.escalation_service import EscalationService
from src.services.journey_service import JourneyService
from src.services.notification_service import NotificationService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock


def _setup(
    max_level: int = 2,
) -> tuple[
    JourneyService,
    CheckInService,
    EscalationService,
    NotificationService,
    InMemoryNotificationOutboxRepository,
    MockOutboxQueueAdapter,
    FrozenClock,
    AuthenticatedUser,
    str,
]:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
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
    notif_service = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=queue,
        provider=provider,
        clock=clock,
    )
    esc_service = EscalationService(
        journey_repository=journey_repo,
        notification_service=notif_service,
        scheduler=scheduler,
        clock=clock,
        policy=EscalationPolicy(max_escalation_level=max_level, step_interval_seconds=180),
    )
    checkin_service = CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        scheduler=scheduler,
        notification_service=notif_service,
        on_overdue_callback=lambda j, now: esc_service.schedule_escalation_step(
            j, delay_seconds=j.grace_period_seconds, now=now
        ),
        clock=clock,
    )
    journey_service = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        checkin_repository=checkin_repo,
        checkin_service=checkin_service,
        notification_service=notif_service,
        clock=clock,
    )

    user = AuthenticatedUser(user_id="u-1", email="asha@example.com", display_name="Asha")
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
    return (
        journey_service,
        checkin_service,
        esc_service,
        notif_service,
        outbox_repo,
        queue,
        clock,
        user,
        contact.contact_id,
    )


def test_escalation_stages_progress_and_expire_without_duplicates() -> None:
    (
        journey_service,
        checkin_service,
        esc_service,
        _,
        outbox_repo,
        queue,
        clock,
        user,
        contact_id,
    ) = _setup(max_level=2)

    journey = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=2),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact_id],
        ),
    )
    assert journey.current_checkin is not None

    # Trigger missed check-in deadline -> OVERDUE (version=2).
    clock.advance(900)
    dl = checkin_service.process_deadline_event(
        ScheduledEventPayload(
            event_id="dl-1",
            journey_id=journey.journey_id,
            checkin_id=journey.current_checkin.checkin_id,
            expected_journey_version=1,
            event_type="CHECKIN_DEADLINE",
            scheduled_for=journey.current_checkin.due_at,
        )
    )
    assert dl["journey_status"] == "OVERDUE"

    # Stage 1 escalation after grace period.
    clock.advance(180)
    esc1_payload = ScheduledEventPayload(
        event_id="esc-1",
        journey_id=journey.journey_id,
        checkin_id=journey.current_checkin.checkin_id,
        expected_journey_version=2,
        event_type="ESCALATION_STEP",
        scheduled_for=clock.utc_now_iso(),
    )
    esc1 = esc_service.process_escalation_event(esc1_payload)
    assert esc1["processed"] is True
    assert esc1["journey_status"] == "ESCALATING"
    assert esc1["escalation_level"] == 1
    assert esc1["notifications_queued"] == 1
    assert len(outbox_repo.list_by_journey(journey.journey_id)) == 1

    # Duplicate stage 1 invocation must be ignored.
    dup1 = esc_service.process_escalation_event(esc1_payload)
    assert dup1["stale_ignored"] is True
    assert len(outbox_repo.list_by_journey(journey.journey_id)) == 1

    # Stage 2 escalation.
    clock.advance(180)
    esc2 = esc_service.process_escalation_event(
        ScheduledEventPayload(
            event_id="esc-2",
            journey_id=journey.journey_id,
            checkin_id=journey.current_checkin.checkin_id,
            expected_journey_version=3,
            event_type="ESCALATION_STEP",
            scheduled_for=clock.utc_now_iso(),
        )
    )
    assert esc2["escalation_level"] == 2
    assert len(outbox_repo.list_by_journey(journey.journey_id)) == 2
    assert len(queue.queued_items) == 2

    # Max level reached -> next trigger expires journey cleanly.
    clock.advance(180)
    exp = esc_service.process_escalation_event(
        ScheduledEventPayload(
            event_id="esc-3",
            journey_id=journey.journey_id,
            checkin_id=journey.current_checkin.checkin_id,
            expected_journey_version=4,
            event_type="ESCALATION_STEP",
            scheduled_for=clock.utc_now_iso(),
        )
    )
    assert exp["journey_status"] == "EXPIRED"


def test_escalation_followup_and_stale_exit_after_safe_arrival() -> None:
    (
        journey_service,
        checkin_service,
        esc_service,
        _,
        outbox_repo,
        _,
        clock,
        user,
        contact_id,
    ) = _setup(max_level=3)

    journey = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=2),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact_id],
        ),
    )
    assert journey.current_checkin is not None
    clock.advance(900)
    checkin_service.process_deadline_event(
        ScheduledEventPayload(
            event_id="dl-1",
            journey_id=journey.journey_id,
            checkin_id=journey.current_checkin.checkin_id,
            expected_journey_version=1,
            event_type="CHECKIN_DEADLINE",
            scheduled_for=journey.current_checkin.due_at,
        )
    )

    clock.advance(180)
    esc_service.process_escalation_event(
        ScheduledEventPayload(
            event_id="esc-1",
            journey_id=journey.journey_id,
            checkin_id=journey.current_checkin.checkin_id,
            expected_journey_version=2,
            event_type="ESCALATION_STEP",
            scheduled_for=clock.utc_now_iso(),
        )
    )

    # Traveller marks safe arrival -> sends follow-up notice and stale escalation exits.
    clock.advance(10)
    journey_service.mark_safe_arrival(user.user_id, journey.journey_id)
    outbox_items = outbox_repo.list_by_journey(journey.journey_id)
    assert [i.template_key for i in outbox_items] == [
        "ESCALATION_MISSED_CHECKIN",
        "ESCALATION_FOLLOWUP_OKAY",
    ]

    stale = esc_service.process_escalation_event(
        ScheduledEventPayload(
            event_id="esc-2",
            journey_id=journey.journey_id,
            checkin_id=journey.current_checkin.checkin_id,
            expected_journey_version=3,
            event_type="ESCALATION_STEP",
            scheduled_for=clock.utc_now_iso(),
        )
    )
    assert stale["stale_ignored"] is True
