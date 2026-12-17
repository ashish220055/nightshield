"""In-memory NotificationOutboxRepository for unit tests and local development."""

from __future__ import annotations

from src.models.notification import NotificationOutboxItem
from src.shared.errors import ConflictError, NotFoundError


class InMemoryNotificationOutboxRepository:
    """In-memory outbox mirroring DynamoDB conditional claim and dedupe semantics."""

    def __init__(self) -> None:
        self._items: dict[str, NotificationOutboxItem] = {}

    def create_if_absent(self, item: NotificationOutboxItem) -> bool:
        if item.notification_id in self._items:
            return False
        self._items[item.notification_id] = item.model_copy(deep=True)
        return True

    def get_by_id(self, notification_id: str) -> NotificationOutboxItem | None:
        stored = self._items.get(notification_id)
        return stored.model_copy(deep=True) if stored is not None else None

    def list_by_journey(self, journey_id: str) -> list[NotificationOutboxItem]:
        records = [
            item.model_copy(deep=True)
            for item in self._items.values()
            if item.journey_id == journey_id
        ]
        records.sort(key=lambda item: (item.created_at, item.notification_id))
        return records

    def claim_for_sending(
        self,
        notification_id: str,
        *,
        max_attempts: int,
        now_iso: str,
    ) -> NotificationOutboxItem | None:
        existing = self._items.get(notification_id)
        if existing is None:
            return None
        eligible = existing.status == "PENDING" or (
            existing.status == "FAILED" and existing.attempt_count < max_attempts
        )
        if not eligible:
            return None

        claimed = existing.model_copy(
            update={
                "status": "SENDING",
                "attempt_count": existing.attempt_count + 1,
                "updated_at": now_iso,
            }
        )
        self._items[notification_id] = claimed
        return claimed.model_copy(deep=True)

    def mark_sent(
        self,
        notification_id: str,
        *,
        provider_message_id: str | None,
        updated_at: str,
    ) -> NotificationOutboxItem:
        existing = self._items.get(notification_id)
        if existing is None:
            raise NotFoundError("Notification outbox item not found.")
        if existing.status != "SENDING":
            raise ConflictError("Notification is not in SENDING state.")

        updated = existing.model_copy(
            update={
                "status": "SENT",
                "provider_message_id": provider_message_id,
                "last_error_code": None,
                "next_attempt_at": None,
                "updated_at": updated_at,
            }
        )
        self._items[notification_id] = updated
        return updated.model_copy(deep=True)

    def mark_failed(
        self,
        notification_id: str,
        *,
        error_code: str,
        next_attempt_at: str | None,
        updated_at: str,
    ) -> NotificationOutboxItem:
        existing = self._items.get(notification_id)
        if existing is None:
            raise NotFoundError("Notification outbox item not found.")
        if existing.status != "SENDING":
            raise ConflictError("Notification is not in SENDING state.")

        updated = existing.model_copy(
            update={
                "status": "FAILED",
                "last_error_code": error_code[:64],
                "next_attempt_at": next_attempt_at,
                "updated_at": updated_at,
            }
        )
        self._items[notification_id] = updated
        return updated.model_copy(deep=True)
