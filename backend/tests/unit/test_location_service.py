"""Unit tests for LocationService validation, consent, rate limit, and TTL retention."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from src.integrations.mocks import MockContactVerificationAdapter
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.journey import CreateJourneyRequest
from src.models.location import SubmitLocationRequest
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_location_repository import InMemoryLocationRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.contact_service import ContactService
from src.services.journey_service import JourneyService
from src.services.location_service import LocationService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock
from src.shared.errors import ConflictError, NotFoundError, RateLimitedError, ValidationAppError


def _setup(
    *,
    location_sharing_enabled: bool = True,
    start_immediately: bool = True,
) -> tuple[
    JourneyService,
    LocationService,
    InMemoryLocationRepository,
    FrozenClock,
    AuthenticatedUser,
    str,
]:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    location_repo = InMemoryLocationRepository(clock=clock)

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
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact.contact_id],
            location_sharing_enabled=location_sharing_enabled,
            start_immediately=start_immediately,
        ),
    )
    location_service = LocationService(
        journey_repository=journey_repo,
        location_repository=location_repo,
        clock=clock,
        min_interval_seconds=15,
        retention_seconds=86400,
    )
    return journey_service, location_service, location_repo, clock, user, journey.journey_id


@pytest.mark.parametrize(
    ("latitude", "longitude", "accuracy"),
    [
        (91.0, 77.5, 10.0),
        (-90.1, 77.5, 10.0),
        (12.9, 181.0, 10.0),
        (12.9, -180.5, 10.0),
        (float("nan"), 77.5, 10.0),
        (12.9, float("inf"), 10.0),
        (12.9, 77.5, -1.0),
        (12.9, 77.5, 10001.0),
    ],
)
def test_submit_location_model_rejects_invalid_coordinates_and_accuracy(
    latitude: float,
    longitude: float,
    accuracy: float,
) -> None:
    with pytest.raises(ValidationError):
        SubmitLocationRequest(
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=accuracy,
            recorded_at=datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC),
        )


def test_submit_location_rejects_future_and_too_old_timestamps() -> None:
    _, location_service, _, clock, user, journey_id = _setup()

    with pytest.raises(ValidationAppError):
        location_service.submit_location(
            user.user_id,
            journey_id,
            SubmitLocationRequest(
                latitude=12.9716,
                longitude=77.5946,
                accuracy_meters=12.0,
                recorded_at=clock.utc_now() + timedelta(seconds=61),
            ),
        )

    with pytest.raises(ValidationAppError):
        location_service.submit_location(
            user.user_id,
            journey_id,
            SubmitLocationRequest(
                latitude=12.9716,
                longitude=77.5946,
                accuracy_meters=12.0,
                recorded_at=clock.utc_now() - timedelta(seconds=3601),
            ),
        )


def test_submit_location_requires_consent_active_state_and_ownership() -> None:
    _, location_service_disabled, _, clock, user, disabled_id = _setup(
        location_sharing_enabled=False
    )
    req = SubmitLocationRequest(
        latitude=12.9716,
        longitude=77.5946,
        accuracy_meters=15.0,
        recorded_at=clock.utc_now(),
    )

    with pytest.raises(ConflictError) as exc:
        location_service_disabled.submit_location(user.user_id, disabled_id, req)
    assert exc.value.code == "LOCATION_SHARING_DISABLED"

    journey_service, location_service_draft, _, _, _, draft_id = _setup(start_immediately=False)
    with pytest.raises(ConflictError) as exc_draft:
        location_service_draft.submit_location(user.user_id, draft_id, req)
    assert exc_draft.value.code == "INVALID_STATE_TRANSITION"

    journey_service.start_journey(user.user_id, draft_id)
    journey_service.mark_safe_arrival(user.user_id, draft_id)
    with pytest.raises(ConflictError) as exc_safe:
        location_service_draft.submit_location(user.user_id, draft_id, req)
    assert exc_safe.value.code == "INVALID_STATE_TRANSITION"

    with pytest.raises(NotFoundError):
        location_service_draft.submit_location("other-user", draft_id, req)


def test_submit_location_enforces_rate_limit_and_24h_ttl_retention() -> None:
    _, location_service, location_repo, clock, user, journey_id = _setup()
    first = SubmitLocationRequest(
        latitude=12.9716,
        longitude=77.5946,
        accuracy_meters=18.0,
        recorded_at=clock.utc_now(),
    )
    accepted = location_service.submit_location(user.user_id, journey_id, first)
    assert accepted.accepted is True
    assert accepted.expires_at_epoch == int(clock.utc_now().timestamp()) + 86400

    clock.advance(10)
    with pytest.raises(RateLimitedError):
        location_service.submit_location(
            user.user_id,
            journey_id,
            SubmitLocationRequest(
                latitude=12.9720,
                longitude=77.5950,
                accuracy_meters=15.0,
                recorded_at=clock.utc_now(),
            ),
        )

    clock.advance(5)
    second = location_service.submit_location(
        user.user_id,
        journey_id,
        SubmitLocationRequest(
            latitude=12.9725,
            longitude=77.5955,
            accuracy_meters=14.0,
            recorded_at=clock.utc_now(),
        ),
    )
    assert second.accepted is True
    latest = location_repo.get_latest(journey_id)
    assert latest is not None
    assert latest.latitude == pytest.approx(12.9725)

    # After 24h TTL expires, repository hides expired coordinates even before DynamoDB sweeps.
    clock.advance(86400)
    assert location_repo.get_latest(journey_id) is None


def test_submit_location_records_android_source_and_rejects_unknown_source() -> None:
    _, location_service, location_repo, clock, user, journey_id = _setup()
    android_req = SubmitLocationRequest(
        latitude=12.9716,
        longitude=77.5946,
        accuracy_meters=8.0,
        recorded_at=clock.utc_now(),
        source="ANDROID",
    )
    location_service.submit_location(user.user_id, journey_id, android_req)
    latest = location_repo.get_latest(journey_id)
    assert latest is not None
    assert latest.source == "ANDROID"

    with pytest.raises(ValidationError):
        SubmitLocationRequest.model_validate(
            {
                "latitude": 12.9716,
                "longitude": 77.5946,
                "accuracy_meters": 8.0,
                "recorded_at": clock.utc_now_iso(),
                "source": "IOS_UNKNOWN",
            }
        )
