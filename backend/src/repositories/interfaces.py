"""Repository protocol interfaces for domain persistence."""

from __future__ import annotations

from typing import Protocol

from src.models.contact import TrustedContact
from src.models.user import UserPreferences, UserProfile


class UserRepository(Protocol):
    """Persistence contract for the DynamoDB Users table."""

    def get_by_id(self, user_id: str) -> UserProfile | None:
        """Fetch a user profile by Cognito sub, or return None if absent."""
        ...

    def create_if_absent(self, profile: UserProfile) -> UserProfile:
        """Insert profile conditionally if absent; return stored profile on conflict."""
        ...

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
        """Update allowed profile attributes for an existing user."""
        ...


class ContactRepository(Protocol):
    """Persistence contract for the DynamoDB TrustedContacts table."""

    def list_by_user(self, user_id: str) -> list[TrustedContact]:
        """List all contacts owned by user_id."""
        ...

    def get_by_id(self, user_id: str, contact_id: str) -> TrustedContact | None:
        """Fetch a single contact owned by user_id."""
        ...

    def create(self, contact: TrustedContact) -> TrustedContact:
        """Persist a newly created trusted contact."""
        ...

    def increment_verification_attempts(
        self,
        user_id: str,
        contact_id: str,
        *,
        expected_attempts: int,
        updated_at: str,
    ) -> TrustedContact:
        """Atomically increment failed verification attempt counter."""
        ...

    def mark_verified(
        self,
        user_id: str,
        contact_id: str,
        *,
        verified_at: str,
    ) -> TrustedContact:
        """Transition a PENDING contact to VERIFIED and clear OTP challenge attributes."""
        ...

    def delete(self, user_id: str, contact_id: str) -> bool:
        """Delete a contact owned by user_id; return True if deleted."""
        ...
