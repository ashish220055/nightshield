"""Repository protocol interfaces for domain persistence."""

from __future__ import annotations

from typing import Protocol

from src.models.checkin import CheckIn
from src.models.contact import NotificationChannel, TrustedContact
from src.models.device import DeviceTokenRecord
from src.models.idempotency import IdempotencyRecord
from src.models.journey import Journey, JourneyEvent
from src.models.location import LocationPoint
from src.models.notification import NotificationOutboxItem
from src.models.share import ShareLink
from src.models.user import UserPreferences, UserProfile


class UserRepository(Protocol):
    """Persistence contract for the DynamoDB Users table."""

    def get_by_id(self, user_id: str) -> UserProfile | None:
        """Fetch a user profile by Cognito sub, or return None if absent."""
        ...

    def get_by_email(self, email: str) -> UserProfile | None:
        """Fetch a user profile by normalized email address, or return None if absent."""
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

    def list_by_email(self, email: str) -> list[TrustedContact]:
        """List trusted contact records targeting email across owners."""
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
        linked_user_id: str | None = None,
        notification_channels: list[NotificationChannel] | None = None,
    ) -> TrustedContact:
        """Transition a contact to VERIFIED, optionally linking a NightShield user."""
        ...

    def mark_declined(
        self,
        user_id: str,
        contact_id: str,
        *,
        updated_at: str,
    ) -> TrustedContact:
        """Revoke/decline a trusted contact invite and clear linking/OTP attributes."""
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


class NotificationOutboxRepository(Protocol):
    """Persistence contract for the DynamoDB NotificationOutbox table."""

    def create_if_absent(self, item: NotificationOutboxItem) -> bool:
        """Insert outbox item conditionally; return True if newly created, False if duplicate."""
        ...

    def get_by_id(self, notification_id: str) -> NotificationOutboxItem | None:
        """Fetch an outbox record by deterministic notification_id."""
        ...

    def list_by_journey(self, journey_id: str) -> list[NotificationOutboxItem]:
        """List outbox records for a journey ordered by creation timestamp."""
        ...

    def claim_for_sending(
        self,
        notification_id: str,
        *,
        max_attempts: int,
        now_iso: str,
    ) -> NotificationOutboxItem | None:
        """Conditionally claim a PENDING or retry-eligible FAILED item for sending."""
        ...

    def mark_sent(
        self,
        notification_id: str,
        *,
        provider_message_id: str | None,
        updated_at: str,
    ) -> NotificationOutboxItem:
        """Transition a claimed SENDING item to SENT."""
        ...

    def mark_failed(
        self,
        notification_id: str,
        *,
        error_code: str,
        next_attempt_at: str | None,
        updated_at: str,
    ) -> NotificationOutboxItem:
        """Transition a claimed SENDING item to FAILED with sanitized error code."""
        ...


class LocationRepository(Protocol):
    """Persistence contract for the DynamoDB JourneyLocations table."""

    def add_point(self, point: LocationPoint) -> LocationPoint:
        """Store a validated location point."""
        ...

    def get_latest(self, journey_id: str) -> LocationPoint | None:
        """Return the latest non-expired location point for journey_id."""
        ...


class ShareRepository(Protocol):
    """Persistence contract for the DynamoDB ShareLinks table."""

    def create(self, share: ShareLink) -> ShareLink:
        """Persist a hashed share link record."""
        ...

    def get_by_token_hash(self, token_hash: str) -> ShareLink | None:
        """Look up a share link by its SHA-256 token_hash."""
        ...

    def list_by_journey(self, journey_id: str) -> list[ShareLink]:
        """List share links belonging to journey_id."""
        ...

    def revoke(self, token_hash: str, *, owner_user_id: str) -> ShareLink:
        """Mark a share link as revoked immediately."""
        ...

    def touch_last_accessed(self, token_hash: str, *, accessed_at: str) -> None:
        """Best-effort update of last_accessed_at."""
        ...


class DeviceTokenRepository(Protocol):
    """Persistence contract for multi-device Android push tokens."""

    def upsert_device(self, record: DeviceTokenRecord) -> DeviceTokenRecord:
        """Create or update a user's registered push device record."""
        ...

    def get_device(self, user_id: str, device_id: str) -> DeviceTokenRecord | None:
        """Fetch a device registration by (user_id, device_id)."""
        ...

    def list_by_user(self, user_id: str) -> list[DeviceTokenRecord]:
        """List all device registrations for user_id."""
        ...

    def disable_device(self, user_id: str, device_id: str, *, updated_at: str) -> None:
        """Disable a device endpoint after invalid/expired token feedback."""
        ...

    def delete_device(self, user_id: str, device_id: str) -> bool:
        """Delete a device registration on user logout/deregistration."""
        ...
