"""Unit tests for Reminder and Deadline scheduler event processors."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.integrations.mocks import MockContactVerificationAdapter, MockSchedulerAdapter
from src.models.checkin import ConfirmCheckInRequest, ScheduledEventPayload
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.journey import CreateJourneyRequest
from src.repositories.memory_checkin_repository import InMemoryCheckInRepository
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.checkin_service import CheckInService
from src.services.contact_service import ContactService
from src.services.journey_service import JourneyService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock


def _setup() -> tuple[
    JourneyService,
    CheckInService,
    InMemoryCheckInRepository,
    FrozenClock,
    AuthenticatedUser,
    str,
]:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    checkin_repo = InMemoryCheckInRepository(journey_repository=journey_repo)

    contact_service = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    checkin_service = CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        scheduler=MockSchedulerAdapter(),
        clock=clock,
    )
    journey_service = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        checkin_repository=checkin_repo,
        checkin_service=checkin_service,
        clock=clock,
    )
    user = AuthenticatedUser(user_id="user-1", email="asha@example.com")
    contact = contact_service.create_contact(
        user.user_id,
        CreateContactRequest(name="Priya", email="p@example.com", notification_channels=["EMAIL"]),
    )
    contact_service.verify_contact(
        user.user_id,
        contact.contact_id,
        VerifyContactRequest(code="123456"),
    )
    return journey_service, checkin_service, checkin_repo, clock, user, contact.contact_id


def test_deadline_early_ontime_duplicate_and_late_recovery() -> None:
    journey_service, checkin_service, checkin_repo, clock, user, contact_id = _setup()

    created = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=2),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact_id],
        ),
    )
    assert created.current_checkin is not None
    chk1_id = created.current_checkin.checkin_id

    deadline_payload = ScheduledEventPayload(
        event_id="evt-dl-1",
        journey_id=created.journey_id,
        checkin_id=chk1_id,
        expected_journey_version=1,
        event_type="CHECKIN_DEADLINE",
        scheduled_for=created.current_checkin.due_at,
    )

    # 1. Early trigger (1 minute before due_at) must not mark missed.
    clock.advance(840)
    early = checkin_service.process_deadline_event(deadline_payload)
    assert early == {"processed": False, "stale_ignored": True, "reason": "early_trigger"}
    assert journey_service.get_journey(user.user_id, created.journey_id).status == "ACTIVE"

    # 2. On-time / past due_at marks journey OVERDUE and check-in MISSED.
    clock.advance(60)
    ontime = checkin_service.process_deadline_event(deadline_payload)
    assert ontime["processed"] is True
    assert ontime["journey_status"] == "OVERDUE"
    assert checkin_repo.get_by_id(created.journey_id, chk1_id).status == "MISSED"  # type: ignore[union-attr]

    # 3. Duplicate scheduler invocation must be ignored safely.
    dup = checkin_service.process_deadline_event(deadline_payload)
    assert dup["processed"] is False
    assert dup["stale_ignored"] is True

    # 4. Traveller late check-in recovers OVERDUE -> ACTIVE and creates check-in #2.
    clock.advance(45)
    recovered = checkin_service.confirm_checkin(
        user.user_id,
        created.journey_id,
        ConfirmCheckInRequest(checkin_id=chk1_id),
    )
    assert recovered.status == "ACTIVE"
    assert recovered.version == 3
    assert recovered.current_checkin is not None
    assert recovered.current_checkin.sequence == 2


def test_stale_schedule_cannot_affect_newer_checkin_or_safe_journey() -> None:
    journey_service, checkin_service, _, clock, user, contact_id = _setup()

    created = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=2),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact_id],
        ),
    )
    assert created.current_checkin is not None
    chk1_id = created.current_checkin.checkin_id

    stale_dl = ScheduledEventPayload(
        event_id="evt-stale-1",
        journey_id=created.journey_id,
        checkin_id=chk1_id,
        expected_journey_version=1,
        event_type="CHECKIN_DEADLINE",
        scheduled_for=created.current_checkin.due_at,
    )

    # Confirm check-in #1 early, advancing to check-in #2 (version=2).
    clock.advance(300)
    after_confirm = checkin_service.confirm_checkin(user.user_id, created.journey_id)
    assert after_confirm.version == 2

    # Advance past check-in #1's original due_at and fire the old schedule.
    clock.advance(700)
    stale_result = checkin_service.process_deadline_event(stale_dl)
    assert stale_result == {
        "processed": False,
        "stale_ignored": True,
        "reason": "stale_or_terminal",
    }
    assert journey_service.get_journey(user.user_id, created.journey_id).status == "ACTIVE"

    # Reminder for valid check-in #2 works, then SAFE journey ignores future events.
    assert after_confirm.current_checkin is not None
    rem2 = ScheduledEventPayload(
        event_id="evt-rem-2",
        journey_id=created.journey_id,
        checkin_id=after_confirm.current_checkin.checkin_id,
        expected_journey_version=2,
        event_type="CHECKIN_REMINDER",
        scheduled_for=after_confirm.current_checkin.reminder_at,
    )
    assert checkin_service.process_reminder_event(rem2)["processed"] is True

    journey_service.mark_safe_arrival(user.user_id, created.journey_id)
    assert checkin_service.process_reminder_event(rem2)["stale_ignored"] is True


def test_location_consent_toggle_does_not_invalidate_scheduled_deadline() -> None:
    journey_service, checkin_service, _, clock, user, contact_id = _setup()

    created = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=2),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact_id],
            location_sharing_enabled=True,
        ),
    )
    assert created.current_checkin is not None

    journey_service.update_location_consent(user.user_id, created.journey_id, enabled=False)
    clock.advance(905)
    res = checkin_service.process_deadline_event(
        ScheduledEventPayload(
            event_id="evt-dl-consent-1",
            journey_id=created.journey_id,
            checkin_id=created.current_checkin.checkin_id,
            expected_journey_version=created.version,
            event_type="CHECKIN_DEADLINE",
            scheduled_for=created.current_checkin.due_at,
        )
    )
    assert res["processed"] is True
    assert res["stale_ignored"] is False
    assert journey_service.get_journey(user.user_id, created.journey_id).status == "OVERDUE"
