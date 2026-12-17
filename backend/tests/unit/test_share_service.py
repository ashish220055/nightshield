"""Unit tests for ShareService hashing, revocation, expiry, staleness, and privacy allowlist."""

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
from src.services.share_service import ShareService, hash_share_token
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock
from src.shared.errors import ConflictError, NotFoundError


def _setup(
    *,
    location_sharing_enabled: bool = True,
) -> tuple[
    JourneyService,
    LocationService,
    ShareService,
    InMemoryShareRepository,
    FrozenClock,
    AuthenticatedUser,
    str,
]:
    clock = FrozenClock(datetime(2026, 12, 17, 19, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    location_repo = InMemoryLocationRepository(clock=clock)
    share_repo = InMemoryShareRepository()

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

    journey_service = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        clock=clock,
    )
    journey = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            origin_label="Office",
            destination_label="Indiranagar",
            expected_arrival_at=clock.utc_now() + timedelta(hours=2),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact.contact_id],
            location_sharing_enabled=location_sharing_enabled,
            start_immediately=True,
        ),
    )
    location_service = LocationService(
        journey_repository=journey_repo,
        location_repository=location_repo,
        clock=clock,
    )
    share_service = ShareService(
        share_repository=share_repo,
        journey_repository=journey_repo,
        location_repository=location_repo,
        clock=clock,
        location_stale_seconds=180,
    )
    return (
        journey_service,
        location_service,
        share_service,
        share_repo,
        clock,
        user,
        journey.journey_id,
    )


def test_create_share_hashes_token_and_never_stores_raw_token() -> None:
    _, _, share_service, share_repo, _, user, journey_id = _setup()

    created = share_service.create_share(
        user.user_id,
        journey_id,
        CreateShareRequest(
            expires_in_seconds=1800,
            include_location=True,
            include_destination=True,
        ),
    )

    assert len(created.token) >= 40
    assert created.share_path == f"/share/{created.token}"

    stored = share_repo.list_by_journey(journey_id)
    assert len(stored) == 1
    assert stored[0].token_hash == hash_share_token(created.token)
    assert len(stored[0].token_hash) == 64
    assert stored[0].token_hash != created.token
    assert created.token not in stored[0].model_dump_json()

    summaries = share_service.list_shares(user.user_id, journey_id)
    assert len(summaries) == 1
    assert "token" not in summaries[0].model_dump()
    assert "token_hash" not in summaries[0].model_dump()


def test_create_share_requires_consent_for_location_and_active_journey() -> None:
    journey_service, _, share_service, _, _, user, journey_id = _setup(
        location_sharing_enabled=False
    )

    with pytest.raises(ConflictError) as exc:
        share_service.create_share(
            user.user_id,
            journey_id,
            CreateShareRequest(expires_in_seconds=600, include_location=True),
        )
    assert exc.value.code == "LOCATION_SHARING_DISABLED"

    # Status-only link is still allowed without location consent.
    status_only = share_service.create_share(
        user.user_id,
        journey_id,
        CreateShareRequest(expires_in_seconds=600, include_location=False),
    )
    assert status_only.permissions.include_location is False

    journey_service.mark_safe_arrival(user.user_id, journey_id)
    with pytest.raises(ConflictError) as exc_terminal:
        share_service.create_share(
            user.user_id,
            journey_id,
            CreateShareRequest(expires_in_seconds=600, include_location=False),
        )
    assert exc_terminal.value.code == "INVALID_STATE_TRANSITION"


def test_public_share_strict_allowlist_and_staleness_and_consent_revocation() -> None:
    journey_service, location_service, share_service, _, clock, user, journey_id = _setup()
    location_service.submit_location(
        user.user_id,
        journey_id,
        SubmitLocationRequest(
            latitude=12.9716,
            longitude=77.5946,
            accuracy_meters=12.5,
            recorded_at=clock.utc_now(),
        ),
    )

    created = share_service.create_share(
        user.user_id,
        journey_id,
        CreateShareRequest(
            expires_in_seconds=3600,
            include_location=True,
            include_destination=True,
        ),
    )

    public_view = share_service.get_public_share(created.token)
    dumped = public_view.model_dump()
    assert set(dumped.keys()) == {
        "status",
        "status_message",
        "destination_label",
        "started_at",
        "expected_arrival_at",
        "next_checkin_due_at",
        "last_updated_at",
        "location",
    }
    assert public_view.destination_label == "Indiranagar"
    assert public_view.location is not None
    assert public_view.location.is_stale is False
    assert "user_id" not in dumped
    assert "journey_id" not in dumped
    assert "share_id" not in dumped
    assert "priya@example.com" not in public_view.model_dump_json()

    # Past stale threshold (180s) -> marks location stale.
    clock.advance(181)
    stale_view = share_service.get_public_share(created.token)
    assert stale_view.location is not None
    assert stale_view.location.is_stale is True

    # Disabling location consent immediately suppresses coordinates from existing links.
    journey_service.update_location_consent(user.user_id, journey_id, enabled=False)
    hidden_view = share_service.get_public_share(created.token)
    assert hidden_view.location is None

    # Terminal state also suppresses live location on existing links.
    journey_service.update_location_consent(user.user_id, journey_id, enabled=True)
    journey_service.mark_safe_arrival(user.user_id, journey_id)
    safe_view = share_service.get_public_share(created.token)
    assert safe_view.status == "SAFE"
    assert safe_view.location is None


def test_public_share_rejects_expired_revoked_and_short_tokens() -> None:
    _, _, share_service, _, clock, user, journey_id = _setup()
    short_lived = share_service.create_share(
        user.user_id,
        journey_id,
        CreateShareRequest(expires_in_seconds=120, include_location=False),
    )
    revocable = share_service.create_share(
        user.user_id,
        journey_id,
        CreateShareRequest(expires_in_seconds=3600, include_location=False),
    )

    with pytest.raises(NotFoundError):
        share_service.get_public_share("too-short")

    # Immediately revoke link -> 404 on subsequent public lookup.
    revoked = share_service.revoke_share(user.user_id, journey_id, revocable.share_id)
    assert revoked.revoked is True
    with pytest.raises(NotFoundError):
        share_service.get_public_share(revocable.token)

    # Application-level expiry check rejects link once clock passes expires_at_epoch.
    clock.advance(120)
    with pytest.raises(NotFoundError):
        share_service.get_public_share(short_lived.token)
