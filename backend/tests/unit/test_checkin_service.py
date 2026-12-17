"""Unit tests for CheckInService confirmation, idempotency, and schedule cleanup."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.integrations.mocks import MockContactVerificationAdapter, MockSchedulerAdapter
from src.models.checkin import ConfirmCheckInRequest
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


class _FailingDeleteScheduler(MockSchedulerAdapter):
    def delete_schedule(self, schedule_name: str) -> None:
        del schedule_name
        raise RuntimeError("transient scheduler failure")


def _setup(
    scheduler: MockSchedulerAdapter | None = None,
) -> tuple[
    JourneyService,
    CheckInService,
    InMemoryCheckInRepository,
    MockSchedulerAdapter,
    FrozenClock,
    AuthenticatedUser,
    str,
]:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    checkin_repo = InMemoryCheckInRepository(journey_repository=journey_repo)
    sched = scheduler or MockSchedulerAdapter()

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
        scheduler=sched,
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

    user = AuthenticatedUser(user_id="user-1", email="asha@example.com", display_name="Asha")
    contact = contact_service.create_contact(
        user.user_id,
        CreateContactRequest(name="Priya", email="p@example.com", notification_channels=["EMAIL"]),
    )
    contact_service.verify_contact(
        user.user_id,
        contact.contact_id,
        VerifyContactRequest(code="123456"),
    )
    return journey_service, checkin_service, checkin_repo, sched, clock, user, contact.contact_id


def test_confirm_checkin_creates_next_and_is_idempotent_on_replay() -> None:
    journey_service, checkin_service, checkin_repo, sched, clock, user, contact_id = _setup()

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
    first_checkin_id = created.current_checkin.checkin_id
    assert len(sched.schedules) == 2  # reminder + deadline

    # Early check-in confirmation at +5 minutes.
    clock.advance(300)
    confirmed = checkin_service.confirm_checkin(
        user.user_id,
        created.journey_id,
        ConfirmCheckInRequest(checkin_id=first_checkin_id),
    )

    assert confirmed.version == 2
    assert confirmed.current_checkin is not None
    assert confirmed.current_checkin.sequence == 2
    assert confirmed.current_checkin.checkin_id != first_checkin_id
    assert confirmed.next_checkin_due_at == "2026-12-17T18:20:00Z"

    first_record = checkin_repo.get_by_id(created.journey_id, first_checkin_id)
    assert first_record is not None
    assert first_record.status == "CONFIRMED"
    assert len(sched.deleted_schedules) == 2
    assert len(sched.schedules) == 2  # next reminder + deadline

    # Replaying confirmation for check-in #1 must not increment version or create #3.
    replayed = checkin_service.confirm_checkin(
        user.user_id,
        created.journey_id,
        ConfirmCheckInRequest(checkin_id=first_checkin_id),
    )
    assert replayed.version == 2
    assert len(checkin_repo.list_by_journey(created.journey_id)) == 2


def test_safe_arrival_cancels_checkin_even_if_scheduler_delete_fails() -> None:
    sched = _FailingDeleteScheduler()
    journey_service, _, checkin_repo, _, clock, user, contact_id = _setup(scheduler=sched)

    created = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=600,
            grace_period_seconds=120,
            contact_ids=[contact_id],
        ),
    )
    assert created.current_checkin is not None

    safe = journey_service.mark_safe_arrival(user.user_id, created.journey_id)
    assert safe.status == "SAFE"

    checkin = checkin_repo.get_by_id(created.journey_id, created.current_checkin.checkin_id)
    assert checkin is not None
    assert checkin.status == "CANCELLED"
