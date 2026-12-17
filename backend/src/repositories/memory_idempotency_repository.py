"""In-memory IdempotencyRepository for unit tests and local dev."""

from __future__ import annotations

from src.models.idempotency import IdempotencyRecord
from src.shared.clock import Clock, SystemClock


class InMemoryIdempotencyRepository:
    """In-memory store mirroring conditional PutItem idempotency semantics."""

    def __init__(self, *, clock: Clock | None = None) -> None:
        self._records: dict[str, IdempotencyRecord] = {}
        self._clock = clock or SystemClock()

    def get_by_key(self, scoped_key: str) -> IdempotencyRecord | None:
        record = self._records.get(scoped_key)
        if record is None:
            return None
        if int(self._clock.utc_now().timestamp()) >= record.expires_at_epoch:
            self._records.pop(scoped_key, None)
            return None
        return record.model_copy(deep=True)

    def save_if_absent(self, record: IdempotencyRecord) -> IdempotencyRecord | None:
        existing = self.get_by_key(record.idempotency_key)
        if existing is not None:
            return existing
        self._records[record.idempotency_key] = record.model_copy(deep=True)
        return None
