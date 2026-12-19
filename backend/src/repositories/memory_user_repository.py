"""In-memory UserRepository for unit tests and local development."""

from __future__ import annotations

from src.models.user import UserPreferences, UserProfile
from src.shared.errors import NotFoundError


class InMemoryUserRepository:
    """Thread-safe-enough local store mirroring DynamoDB conditional create semantics."""

    def __init__(self) -> None:
        self._users: dict[str, UserProfile] = {}

    def get_by_id(self, user_id: str) -> UserProfile | None:
        stored = self._users.get(user_id)
        return stored.model_copy(deep=True) if stored is not None else None

    def get_by_email(self, email: str) -> UserProfile | None:
        normalized = email.strip().lower()
        if not normalized:
            return None
        for profile in self._users.values():
            if profile.email and profile.email.strip().lower() == normalized:
                return profile.model_copy(deep=True)
        return None

    def create_if_absent(self, profile: UserProfile) -> UserProfile:
        existing = self._users.get(profile.user_id)
        if existing is not None:
            return existing.model_copy(deep=True)
        stored = profile.model_copy(deep=True)
        self._users[profile.user_id] = stored
        return stored.model_copy(deep=True)

    def update_profile(
        self,
        user_id: str,
        *,
        display_name: str | None = None,
        phone_e164: str | None = None,
        clear_phone: bool = False,
        timezone: str | None = None,
        preferences: UserPreferences | None = None,
        updated_at: str,
    ) -> UserProfile:
        existing = self._users.get(user_id)
        if existing is None:
            raise NotFoundError("User profile not found.")

        updates: dict[str, object] = {"updated_at": updated_at}
        if display_name is not None:
            updates["display_name"] = display_name
        if clear_phone:
            updates["phone_e164"] = None
        elif phone_e164 is not None:
            updates["phone_e164"] = phone_e164
        if timezone is not None:
            updates["timezone"] = timezone
        if preferences is not None:
            updates["preferences"] = preferences

        updated = existing.model_copy(update=updates)
        self._users[user_id] = updated
        return updated.model_copy(deep=True)

    def set_active_journey(self, user_id: str, journey_id: str, *, updated_at: str) -> None:
        existing = self._users.get(user_id)
        if existing is None:
            raise NotFoundError("User profile not found.")
        if existing.active_journey_id is not None:
            from src.shared.errors import ConflictError

            raise ConflictError(
                "An active journey is already in progress.",
                code="ACTIVE_JOURNEY_EXISTS",
            )
        self._users[user_id] = existing.model_copy(
            update={"active_journey_id": journey_id, "updated_at": updated_at}
        )

    def clear_active_journey(self, user_id: str, journey_id: str, *, updated_at: str) -> None:
        existing = self._users.get(user_id)
        if existing is None:
            raise NotFoundError("User profile not found.")
        if existing.active_journey_id == journey_id:
            self._users[user_id] = existing.model_copy(
                update={"active_journey_id": None, "updated_at": updated_at}
            )
