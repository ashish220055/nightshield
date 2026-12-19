"""In-memory ContactRepository for unit tests and local development."""

from __future__ import annotations

from src.models.contact import NotificationChannel, TrustedContact
from src.shared.errors import ConflictError, NotFoundError


class InMemoryContactRepository:
    """In-memory store mirroring TrustedContacts conditional DynamoDB operations."""

    def __init__(self) -> None:
        self._contacts: dict[tuple[str, str], TrustedContact] = {}

    def list_by_user(self, user_id: str) -> list[TrustedContact]:
        items = [
            contact.model_copy(deep=True)
            for (owner_id, _), contact in self._contacts.items()
            if owner_id == user_id
        ]
        items.sort(key=lambda item: item.created_at)
        return items

    def list_by_email(self, email: str) -> list[TrustedContact]:
        normalized = email.strip().lower()
        if not normalized:
            return []
        items = [
            contact.model_copy(deep=True)
            for contact in self._contacts.values()
            if contact.email and contact.email.strip().lower() == normalized
        ]
        items.sort(key=lambda item: item.created_at)
        return items

    def get_by_id(self, user_id: str, contact_id: str) -> TrustedContact | None:
        contact = self._contacts.get((user_id, contact_id))
        return contact.model_copy(deep=True) if contact is not None else None

    def create(self, contact: TrustedContact) -> TrustedContact:
        key = (contact.user_id, contact.contact_id)
        if key in self._contacts:
            raise ConflictError("Contact already exists.")
        stored = contact.model_copy(deep=True)
        self._contacts[key] = stored
        return stored.model_copy(deep=True)

    def increment_verification_attempts(
        self,
        user_id: str,
        contact_id: str,
        *,
        expected_attempts: int,
        updated_at: str,
    ) -> TrustedContact:
        key = (user_id, contact_id)
        existing = self._contacts.get(key)
        if existing is None:
            raise NotFoundError("Trusted contact not found.")
        if existing.verification_status != "PENDING":
            raise ConflictError("Contact is not pending verification.")
        if existing.verification_attempts != expected_attempts:
            raise ConflictError("Concurrent verification update detected. Please retry.")

        updated = existing.model_copy(
            update={
                "verification_attempts": existing.verification_attempts + 1,
                "updated_at": updated_at,
            }
        )
        self._contacts[key] = updated
        return updated.model_copy(deep=True)

    def mark_verified(
        self,
        user_id: str,
        contact_id: str,
        *,
        verified_at: str,
        linked_user_id: str | None = None,
        notification_channels: list[NotificationChannel] | None = None,
    ) -> TrustedContact:
        key = (user_id, contact_id)
        existing = self._contacts.get(key)
        if existing is None:
            raise NotFoundError("Trusted contact not found.")
        if existing.verification_status == "REVOKED" or (
            linked_user_id is None and existing.verification_status != "PENDING"
        ):
            raise ConflictError("Contact is already verified or revoked.")

        updates: dict[str, object] = {
            "verification_status": "VERIFIED",
            "verified_at": existing.verified_at or verified_at,
            "updated_at": verified_at,
            "verification_code_hash": None,
            "verification_expires_at_epoch": None,
        }
        if linked_user_id is not None:
            updates["linked_user_id"] = linked_user_id
        if notification_channels is not None:
            updates["notification_channels"] = notification_channels

        updated = existing.model_copy(update=updates)
        self._contacts[key] = updated
        return updated.model_copy(deep=True)

    def mark_declined(
        self,
        user_id: str,
        contact_id: str,
        *,
        updated_at: str,
    ) -> TrustedContact:
        key = (user_id, contact_id)
        existing = self._contacts.get(key)
        if existing is None:
            raise NotFoundError("Trusted contact not found.")
        updated = existing.model_copy(
            update={
                "verification_status": "REVOKED",
                "linked_user_id": None,
                "updated_at": updated_at,
                "verification_code_hash": None,
                "verification_expires_at_epoch": None,
            }
        )
        self._contacts[key] = updated
        return updated.model_copy(deep=True)

    def delete(self, user_id: str, contact_id: str) -> bool:
        return self._contacts.pop((user_id, contact_id), None) is not None
