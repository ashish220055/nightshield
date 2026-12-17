"""In-memory CheckInRepository backed by the shared InMemoryJourneyRepository store."""

from __future__ import annotations

from src.models.checkin import CheckIn
from src.repositories.memory_journey_repository import InMemoryJourneyRepository


class InMemoryCheckInRepository:
    """Read check-in items stored atomically via InMemoryJourneyRepository."""

    def __init__(self, *, journey_repository: InMemoryJourneyRepository) -> None:
        self._journey_repo = journey_repository

    def get_by_id(self, journey_id: str, checkin_id: str) -> CheckIn | None:
        return self._journey_repo.get_checkin(journey_id, checkin_id)

    def list_by_journey(self, journey_id: str) -> list[CheckIn]:
        return self._journey_repo.list_checkins(journey_id)
