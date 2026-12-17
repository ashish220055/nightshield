"""In-memory LocationRepository for unit tests and local development."""

from __future__ import annotations

from src.models.location import LocationPoint
from src.shared.clock import Clock, SystemClock


class InMemoryLocationRepository:
    """In-memory JourneyLocations store with TTL awareness."""

    def __init__(self, *, clock: Clock | None = None) -> None:
        self._points: dict[str, list[LocationPoint]] = {}
        self._clock = clock or SystemClock()

    def add_point(self, point: LocationPoint) -> LocationPoint:
        stored = point.model_copy(deep=True)
        bucket = self._points.setdefault(point.journey_id, [])
        bucket.append(stored)
        bucket.sort(key=lambda item: item.recorded_at_seq)
        return stored.model_copy(deep=True)

    def get_latest(self, journey_id: str) -> LocationPoint | None:
        now_epoch = int(self._clock.utc_now().timestamp())
        points = [
            item for item in self._points.get(journey_id, []) if item.expires_at_epoch > now_epoch
        ]
        if not points:
            return None
        return points[-1].model_copy(deep=True)
