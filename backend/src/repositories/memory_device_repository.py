"""In-memory DeviceTokenRepository for unit tests and local dev server."""

from __future__ import annotations

from src.models.device import DeviceTokenRecord


class InMemoryDeviceTokenRepository:
    """Thread-safe-enough local dictionary store for DeviceTokenRecord items."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], DeviceTokenRecord] = {}

    def upsert_device(self, record: DeviceTokenRecord) -> DeviceTokenRecord:
        self._items[(record.user_id, record.device_id)] = record
        return record

    def get_device(self, user_id: str, device_id: str) -> DeviceTokenRecord | None:
        return self._items.get((user_id, device_id))

    def list_by_user(self, user_id: str) -> list[DeviceTokenRecord]:
        return [item for (uid, _), item in self._items.items() if uid == user_id]

    def disable_device(self, user_id: str, device_id: str, *, updated_at: str) -> None:
        existing = self._items.get((user_id, device_id))
        if existing is not None:
            self._items[(user_id, device_id)] = existing.model_copy(
                update={"enabled": False, "updated_at": updated_at}
            )

    def delete_device(self, user_id: str, device_id: str) -> bool:
        return self._items.pop((user_id, device_id), None) is not None
