"""In-memory JourneyRepository and JourneyEvents store for unit tests and local dev."""

from __future__ import annotations

import base64
import json

from src.models.checkin import CheckIn
from src.models.journey import Journey, JourneyEvent
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.shared.errors import ConflictError, NotFoundError


class InMemoryJourneyRepository:
    """In-memory repository mirroring DynamoDB conditional transactions and GSI sorting."""

    def __init__(self, *, user_repository: InMemoryUserRepository) -> None:
        self._users = user_repository
        self._journeys: dict[str, Journey] = {}
        self._events: dict[str, list[JourneyEvent]] = {}
        self._checkins: dict[tuple[str, str], CheckIn] = {}

    def get_by_id(self, journey_id: str) -> Journey | None:
        stored = self._journeys.get(journey_id)
        return stored.model_copy(deep=True) if stored is not None else None

    def list_by_user(
        self,
        user_id: str,
        *,
        limit: int = 20,
        next_token: str | None = None,
    ) -> tuple[list[Journey], str | None]:
        items = [
            journey.model_copy(deep=True)
            for journey in self._journeys.values()
            if journey.user_id == user_id
        ]
        items.sort(key=lambda item: (item.created_at, item.journey_id), reverse=True)

        offset = 0
        if next_token:
            try:
                padding = "=" * (-len(next_token) % 4)
                decoded = base64.urlsafe_b64decode(f"{next_token}{padding}").decode("utf-8")
                offset = int(json.loads(decoded)["offset"])
            except (ValueError, KeyError, json.JSONDecodeError):
                offset = 0

        page = items[offset : offset + limit]
        new_next_token: str | None = None
        if offset + limit < len(items):
            raw = json.dumps({"offset": offset + limit}).encode("utf-8")
            new_next_token = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        return page, new_next_token

    def create_journey(
        self,
        journey: Journey,
        *,
        event: JourneyEvent,
        acquire_active_guard: bool,
        checkin: CheckIn | None = None,
    ) -> Journey:
        if journey.journey_id in self._journeys:
            raise ConflictError("Journey already exists.")
        if acquire_active_guard:
            self._users.set_active_journey(
                journey.user_id,
                journey.journey_id,
                updated_at=journey.updated_at,
            )

        stored = journey.model_copy(deep=True)
        self._journeys[journey.journey_id] = stored
        self._events.setdefault(journey.journey_id, []).append(event.model_copy(deep=True))
        if checkin is not None:
            self._checkins[(checkin.journey_id, checkin.checkin_id)] = checkin.model_copy(deep=True)
        return stored.model_copy(deep=True)

    def transition_journey(
        self,
        *,
        journey_id: str,
        expected_version: int,
        expected_status: str,
        updated_journey: Journey,
        event: JourneyEvent,
        acquire_active_guard: bool = False,
        release_active_guard: bool = False,
        expected_checkin_id: str | None = None,
        expected_checkin_status: str | None = None,
        updated_checkin: CheckIn | None = None,
        new_checkin: CheckIn | None = None,
    ) -> Journey:
        current = self._journeys.get(journey_id)
        if current is None:
            raise NotFoundError("Journey not found.")
        if current.version != expected_version or current.status != expected_status:
            raise ConflictError(
                "Journey state changed concurrently. Please retry.",
                code="CONCURRENT_MODIFICATION",
            )

        if expected_checkin_id is not None:
            current_checkin = self._checkins.get((journey_id, expected_checkin_id))
            if (
                current_checkin is None
                or expected_checkin_status is None
                or current_checkin.status != expected_checkin_status
            ):
                raise ConflictError(
                    "Check-in state changed concurrently. Please retry.",
                    code="CONCURRENT_MODIFICATION",
                )

        if acquire_active_guard:
            self._users.set_active_journey(
                updated_journey.user_id,
                journey_id,
                updated_at=updated_journey.updated_at,
            )
        if release_active_guard:
            self._users.clear_active_journey(
                updated_journey.user_id,
                journey_id,
                updated_at=updated_journey.updated_at,
            )

        stored = updated_journey.model_copy(deep=True)
        self._journeys[journey_id] = stored
        self._events.setdefault(journey_id, []).append(event.model_copy(deep=True))
        if updated_checkin is not None:
            self._checkins[(journey_id, updated_checkin.checkin_id)] = updated_checkin.model_copy(
                deep=True
            )
        if new_checkin is not None:
            self._checkins[(journey_id, new_checkin.checkin_id)] = new_checkin.model_copy(deep=True)
        return stored.model_copy(deep=True)

    def get_checkin(self, journey_id: str, checkin_id: str) -> CheckIn | None:
        item = self._checkins.get((journey_id, checkin_id))
        return item.model_copy(deep=True) if item is not None else None

    def list_checkins(self, journey_id: str) -> list[CheckIn]:
        items = [
            item.model_copy(deep=True)
            for (jid, _), item in self._checkins.items()
            if jid == journey_id
        ]
        items.sort(key=lambda item: item.sequence)
        return items

    def list_events(self, journey_id: str) -> list[JourneyEvent]:
        events = [item.model_copy(deep=True) for item in self._events.get(journey_id, [])]
        events.sort(key=lambda item: item.occurred_at_event_id)
        return events

    def append_event(self, event: JourneyEvent) -> None:
        self._events.setdefault(event.journey_id, []).append(event.model_copy(deep=True))
