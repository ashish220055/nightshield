"""Location ingestion service with consent, validation, rate-limit, and TTL enforcement."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from src.domain.journey_state_machine import is_active_guarded_state
from src.models.location import LocationPoint, LocationUpdateResponse, SubmitLocationRequest
from src.repositories.interfaces import JourneyRepository, LocationRepository
from src.shared.clock import Clock, SystemClock, format_utc_iso
from src.shared.errors import ConflictError, NotFoundError, RateLimitedError, ValidationAppError


def _parse_utc(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(UTC)


class LocationService:
    """Validate and store opt-in location points for active journeys."""

    def __init__(
        self,
        *,
        journey_repository: JourneyRepository,
        location_repository: LocationRepository,
        clock: Clock | None = None,
        min_interval_seconds: int = 15,
        retention_seconds: int = 86400,
    ) -> None:
        self._journeys = journey_repository
        self._locations = location_repository
        self._clock = clock or SystemClock()
        self._min_interval_seconds = min_interval_seconds
        self._retention_seconds = retention_seconds

    def submit_location(
        self,
        user_id: str,
        journey_id: str,
        request: SubmitLocationRequest,
    ) -> LocationUpdateResponse:
        journey = self._journeys.get_by_id(journey_id)
        if journey is None or journey.user_id != user_id:
            raise NotFoundError("Journey not found.")

        if not is_active_guarded_state(journey.status):
            raise ConflictError(
                "Location updates are only accepted for active journeys.",
                code="INVALID_STATE_TRANSITION",
            )

        if not journey.location_sharing_enabled:
            raise ConflictError(
                "Location sharing is disabled for this journey.",
                code="LOCATION_SHARING_DISABLED",
            )

        now = self._clock.utc_now()
        if request.recorded_at > now + timedelta(seconds=60):
            raise ValidationAppError("Location timestamp cannot be in the future.")
        if request.recorded_at < now - timedelta(seconds=3600):
            raise ValidationAppError("Location reading is too old to ingest.")

        latest = self._locations.get_latest(journey_id)
        if latest is not None:
            elapsed = (now - _parse_utc(latest.received_at)).total_seconds()
            if elapsed < self._min_interval_seconds:
                raise RateLimitedError(
                    "Location updates are limited to once every "
                    f"{self._min_interval_seconds} seconds."
                )

        now_iso = format_utc_iso(now)
        expires_at_epoch = int(now.timestamp()) + self._retention_seconds
        point = LocationPoint(
            journey_id=journey_id,
            recorded_at_seq=f"{now_iso}#{uuid4()}",
            latitude=request.latitude,
            longitude=request.longitude,
            accuracy_meters=request.accuracy_meters,
            recorded_at=format_utc_iso(request.recorded_at),
            received_at=now_iso,
            source=request.source,
            expires_at_epoch=expires_at_epoch,
        )
        self._locations.add_point(point)
        return LocationUpdateResponse(
            accepted=True,
            received_at=now_iso,
            expires_at_epoch=expires_at_epoch,
        )
