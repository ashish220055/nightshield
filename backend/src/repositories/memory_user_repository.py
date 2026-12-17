"""In-memory UserRepository for unit tests and local development."""

from __future__ import annotations

from src.models.user import UserProfile


class InMemoryUserRepository:
    """Thread-safe-enough local store mirroring DynamoDB conditional create semantics."""

    def __init__(self) -> None:
        self._users: dict[str, UserProfile] = {}

    def get_by_id(self, user_id: str) -> UserProfile | None:
        stored = self._users.get(user_id)
        return stored.model_copy(deep=True) if stored is not None else None

    def create_if_absent(self, profile: UserProfile) -> UserProfile:
        existing = self._users.get(profile.user_id)
        if existing is not None:
            return existing.model_copy(deep=True)
        stored = profile.model_copy(deep=True)
        self._users[profile.user_id] = stored
        return stored.model_copy(deep=True)
