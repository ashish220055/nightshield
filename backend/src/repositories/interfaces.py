"""Repository protocol interfaces for domain persistence."""

from __future__ import annotations

from typing import Protocol

from src.models.user import UserProfile


class UserRepository(Protocol):
    """Persistence contract for the DynamoDB Users table."""

    def get_by_id(self, user_id: str) -> UserProfile | None:
        """Fetch a user profile by Cognito sub, or return None if absent."""
        ...

    def create_if_absent(self, profile: UserProfile) -> UserProfile:
        """Insert profile conditionally if absent; return stored profile on conflict."""
        ...
