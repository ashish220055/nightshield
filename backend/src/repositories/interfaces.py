"""Repository protocol interfaces for domain persistence."""

from __future__ import annotations

from typing import Protocol

from src.models.checkin import CheckIn
from src.models.contact import TrustedContact
from src.models.idempotency import IdempotencyRecord
from src.models.journey import Journey, JourneyEvent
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


class JourneyRepository(Protocol):
    """Persistence contract for Journeys, JourneyEvents, and active-journey guard."""

    def get_by_id(self, journey_id: str) -> Journey | None:
        """Fetch a journey by journey_id."""
        ...

    def list_by_user(
        self,
        user_id: str,
        *,
        limit: int = 20,
        next_token: str | None = None,
    ) -> tuple[list[Journey], str | None]:
        """List journeys owned by user_id ordered newest-first."""
        ...

    def create_journey(
        self,
        journey: Journey,
        *,
        event: JourneyEvent,
        acquire_active_guard: bool,
        checkin: CheckIn | None = None,
    ) -> Journey:
        """Persist a new journey + event (+ initial check-in), atomically guarding active."""
        ...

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
        """Atomically transition journey/check-in state, update guard if needed, and log event."""
        ...

    def list_events(self, journey_id: str) -> list[JourneyEvent]:
        """List audit events for a journey ordered chronologically."""
        ...

    def append_event(self, event: JourneyEvent) -> None:
        """Append a single audit event to JourneyEvents."""
        ...


class CheckInRepository(Protocol):
    """Persistence contract for the DynamoDB CheckIns table."""

    def get_by_id(self, journey_id: str, checkin_id: str) -> CheckIn | None:
        """Fetch a check-in record by (journey_id, checkin_id)."""
        ...

    def list_by_journey(self, journey_id: str) -> list[CheckIn]:
        """List all check-ins for a journey ordered by sequence."""
        ...


class IdempotencyRepository(Protocol):
    """Persistence contract for IdempotencyRecords."""

    def get_by_key(self, scoped_key: str) -> IdempotencyRecord | None:
        """Fetch an existing idempotency record by scoped key."""
        ...

    def save_if_absent(self, record: IdempotencyRecord) -> IdempotencyRecord | None:
        """Persist a new record conditionally; return existing record if key already exists."""
        ...
