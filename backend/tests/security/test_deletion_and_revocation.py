"""Security tests for contact deletion, immediate share revocation, and TTL deletion."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.integrations.mocks import MockContactVerificationAdapter
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.journey import CreateJourneyRequest
from src.models.location import SubmitLocationRequest
from src.models.share import CreateShareRequest
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_location_repository import InMemoryLocationRepository
from src.repositories.memory_share_repository import InMemoryShareRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.contact_service import ContactService
from src.services.journey_service import JourneyService
from src.services.location_service import LocationService
from src.services.share_service import ShareService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock
from src.shared.errors import ConflictError, NotFoundError


def test_contact_deletion_guard_and_post_journey_cleanup() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 22, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)

    contact_svc = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    user = AuthenticatedUser(user_id="user-del-1", email="del@example.com")
    primary = contact_svc.create_contact(
        user.user_id,
        CreateContactRequest(
            name="Primary", email="p@example.com", notification_channels=["EMAIL"]
        ),
    )
    backup = contact_svc.create_contact(
        user.user_id,
        CreateContactRequest(name="Backup", email="b@example.com", notification_channels=["EMAIL"]),
    )
    contact_svc.verify_contact(
        user.user_id, primary.contact_id, VerifyContactRequest(code="123456")
    )
    contact_svc.verify_contact(user.user_id, backup.contact_id, VerifyContactRequest(code="123456"))

    # Unused contact can be deleted immediately.
    contact_svc.delete_contact(user.user_id, backup.contact_id)
    assert [c.contact_id for c in contact_svc.list_contacts(user.user_id)] == [primary.contact_id]

    journey_svc = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        clock=clock,
    )
    created = journey_svc.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Hostel",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[primary.contact_id],
            location_sharing_enabled=False,
            start_immediately=True,
        ),
    )

    # Cannot delete the sole verified contact of an active journey.
    with pytest.raises(ConflictError):
        contact_svc.delete_contact(user.user_id, primary.contact_id)

    # Once journey is completed (SAFE), contact deletion succeeds cleanly.
    journey_svc.mark_safe_arrival(user.user_id, created.journey_id)
    contact_svc.delete_contact(user.user_id, primary.contact_id)
    assert contact_svc.list_contacts(user.user_id) == []


def test_immediate_share_revocation_consent_revocation_and_ttl_expiry() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 22, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    location_repo = InMemoryLocationRepository(clock=clock)
    share_repo = InMemoryShareRepository()

    contact_svc = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    user = AuthenticatedUser(user_id="user-rev-1", email="rev@example.com")
    contact = contact_svc.create_contact(
        user.user_id,
        CreateContactRequest(name="Priya", email="p@example.com", notification_channels=["EMAIL"]),
    )
    contact_svc.verify_contact(
        user.user_id, contact.contact_id, VerifyContactRequest(code="123456")
    )

    journey_svc = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        clock=clock,
    )
    location_svc = LocationService(
        journey_repository=journey_repo,
        location_repository=location_repo,
        clock=clock,
        retention_seconds=600,
    )
    share_svc = ShareService(
        share_repository=share_repo,
        journey_repository=journey_repo,
        location_repository=location_repo,
        clock=clock,
    )

    journey = journey_svc.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=2),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact.contact_id],
            location_sharing_enabled=True,
            start_immediately=True,
        ),
    )
    location_svc.submit_location(
        user.user_id,
        journey.journey_id,
        SubmitLocationRequest(
            latitude=12.9716,
            longitude=77.5946,
            accuracy_meters=12.0,
            recorded_at=clock.utc_now(),
        ),
    )

    link_a = share_svc.create_share(
        user.user_id,
        journey.journey_id,
        CreateShareRequest(expires_in_seconds=1200, include_location=True),
    )
    link_b = share_svc.create_share(
        user.user_id,
        journey.journey_id,
        CreateShareRequest(expires_in_seconds=300, include_location=True),
    )

    assert share_svc.get_public_share(link_a.token).location is not None

    # Disabling location consent blocks ingestion and removes coordinates from link_a.
    journey_svc.update_location_consent(user.user_id, journey.journey_id, enabled=False)
    with pytest.raises(ConflictError) as exc:
        location_svc.submit_location(
            user.user_id,
            journey.journey_id,
            SubmitLocationRequest(
                latitude=12.972,
                longitude=77.595,
                accuracy_meters=10.0,
                recorded_at=clock.utc_now(),
            ),
        )
    assert exc.value.code == "LOCATION_SHARING_DISABLED"
    assert share_svc.get_public_share(link_a.token).location is None

    # Immediate share revocation rejects subsequent access right away.
    share_svc.revoke_share(user.user_id, journey.journey_id, link_a.share_id)
    with pytest.raises(NotFoundError):
        share_svc.get_public_share(link_a.token)

    # Application-level TTL expiry hides link_b & location before DynamoDB TTL cleanup.
    clock.advance(601)
    with pytest.raises(NotFoundError):
        share_svc.get_public_share(link_b.token)
    assert location_repo.get_latest(journey.journey_id) is None
