"""Contract tests for Reminder and Deadline scheduler Lambda handlers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.handlers.scheduler_events import deadline_handler, reminder_handler
from src.integrations.mocks import MockContactVerificationAdapter, MockSchedulerAdapter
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
from src.shared.config import Settings


def test_scheduler_handlers_process_reminder_and_deadline() -> None:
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

    journey = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact.contact_id],
        ),
    )
    assert journey.current_checkin is not None
    settings = Settings.model_validate({"app_env": "dev"})

    rem_result = reminder_handler(
        {
            "event_id": "rem-1",
            "journey_id": journey.journey_id,
            "checkin_id": journey.current_checkin.checkin_id,
            "expected_journey_version": 1,
            "event_type": "CHECKIN_REMINDER",
            "scheduled_for": journey.current_checkin.reminder_at,
        },
        checkin_service=checkin_service,
        settings=settings,
    )
    assert rem_result["processed"] is True

    clock.advance(905)
    dl_result = deadline_handler(
        {
            "event_id": "dl-1",
            "journey_id": journey.journey_id,
            "checkin_id": journey.current_checkin.checkin_id,
            "expected_journey_version": 1,
            "event_type": "CHECKIN_DEADLINE",
            "scheduled_for": journey.current_checkin.due_at,
        },
        checkin_service=checkin_service,
        settings=settings,
    )
    assert dl_result["processed"] is True
    assert dl_result["journey_status"] == "OVERDUE"
