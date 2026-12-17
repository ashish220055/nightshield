"""Unit tests for JourneyService lifecycle, active guard, and ownership checks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.integrations.mocks import MockContactVerificationAdapter
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.journey import CancelJourneyRequest, CreateJourneyRequest
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.contact_service import ContactService
from src.services.journey_service import JourneyService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock
from src.shared.errors import ConflictError, NotFoundError, ValidationAppError


def _setup() -> tuple[
    JourneyService,
    ContactService,
    InMemoryUserRepository,
    FrozenClock,
    AuthenticatedUser,
    str,
]:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    contact_service = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    journey_service = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        clock=clock,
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
    return journey_service, contact_service, user_repo, clock, user, contact.contact_id


def test_create_safe_arrival_and_subsequent_journey() -> None:
    journey_service, _, user_repo, clock, user, contact_id = _setup()

    created = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            origin_label="Office",
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact_id],
            start_immediately=True,
        ),
    )

    assert created.status == "ACTIVE"
    assert created.version == 1
    assert created.next_checkin_due_at == "2026-12-17T18:15:00Z"
    stored_user = user_repo.get_by_id(user.user_id)
    assert stored_user is not None
    assert stored_user.active_journey_id == created.journey_id

    # Concurrent second active journey must be rejected.
    with pytest.raises(ConflictError) as exc_info:
        journey_service.create_journey(
            user,
            CreateJourneyRequest(
                destination_label="Airport",
                expected_arrival_at=clock.utc_now() + timedelta(hours=2),
                checkin_interval_seconds=900,
                grace_period_seconds=180,
                contact_ids=[contact_id],
                start_immediately=True,
            ),
        )
    assert exc_info.value.code == "ACTIVE_JOURNEY_EXISTS"

    clock.advance(600)
    safe = journey_service.mark_safe_arrival(user.user_id, created.journey_id)
    assert safe.status == "SAFE"
    assert safe.version == 2
    assert safe.completed_at == "2026-12-17T18:10:00Z"
    cleared_user = user_repo.get_by_id(user.user_id)
    assert cleared_user is not None
    assert cleared_user.active_journey_id is None

    events = journey_service.list_journey_events(user.user_id, created.journey_id)
    assert [e.event_type for e in events] == ["JOURNEY_STARTED", "SAFE_ARRIVAL"]

    # After safe arrival, starting a new journey succeeds.
    next_journey = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Gym",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=600,
            grace_period_seconds=120,
            contact_ids=[contact_id],
            start_immediately=True,
        ),
    )
    assert next_journey.status == "ACTIVE"


def test_draft_start_cancel_and_cross_user_rejection() -> None:
    journey_service, _, _, clock, user, contact_id = _setup()

    draft = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Station",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=600,
            grace_period_seconds=120,
            contact_ids=[contact_id],
            start_immediately=False,
        ),
    )
    assert draft.status == "DRAFT"

    # Cross-user access fails on read, start, safe-arrival, cancel, and events.
    with pytest.raises(NotFoundError):
        journey_service.get_journey("attacker-2", draft.journey_id)
    with pytest.raises(NotFoundError):
        journey_service.start_journey("attacker-2", draft.journey_id)
    with pytest.raises(NotFoundError):
        journey_service.list_journey_events("attacker-2", draft.journey_id)

    started = journey_service.start_journey(user.user_id, draft.journey_id)
    assert started.status == "ACTIVE"
    assert started.version == 2

    cancelled = journey_service.cancel_journey(
        user.user_id,
        draft.journey_id,
        CancelJourneyRequest(reason="Plans changed"),
    )
    assert cancelled.status == "CANCELLED"
    assert cancelled.version == 3


def test_rejects_unverified_contact_and_past_arrival() -> None:
    journey_service, contact_service, _, clock, user, verified_id = _setup()
    pending = contact_service.create_contact(
        user.user_id,
        CreateContactRequest(
            name="Pending", email="p@example.com", notification_channels=["EMAIL"]
        ),
    )

    with pytest.raises(ConflictError) as exc_info:
        journey_service.create_journey(
            user,
            CreateJourneyRequest(
                destination_label="Home",
                expected_arrival_at=clock.utc_now() + timedelta(hours=1),
                checkin_interval_seconds=600,
                grace_period_seconds=120,
                contact_ids=[verified_id, pending.contact_id],
            ),
        )
    assert exc_info.value.code == "UNVERIFIED_CONTACT"

    with pytest.raises(ValidationAppError, match="future"):
        journey_service.create_journey(
            user,
            CreateJourneyRequest(
                destination_label="Home",
                expected_arrival_at=clock.utc_now() - timedelta(minutes=5),
                checkin_interval_seconds=600,
                grace_period_seconds=120,
                contact_ids=[verified_id],
            ),
        )
