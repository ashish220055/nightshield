"""Idempotency enforcement service for side-effecting API operations."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from src.models.idempotency import IdempotencyRecord
from src.repositories.interfaces import IdempotencyRepository
from src.shared.clock import Clock, SystemClock
from src.shared.errors import ConflictError, ValidationAppError


def compute_request_hash(payload: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash of canonical JSON request data."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_scoped_idempotency_key(user_id: str, operation: str, client_key: str) -> str:
    """Scope an idempotency key to caller and operation."""
    return f"{user_id}#{operation}#{client_key}"


def validate_idempotency_key(raw_key: str | None, *, required: bool) -> str | None:
    """Validate an HTTP Idempotency-Key header value."""
    if raw_key is None or not raw_key.strip():
        if required:
            raise ValidationAppError("Idempotency-Key header is required.")
        return None
    trimmed = raw_key.strip()
    if len(trimmed) > 128:
        raise ValidationAppError("Idempotency-Key header must not exceed 128 characters.")
    return trimmed


class IdempotencyService:
    """Replay safe responses on retries and reject conflicting key reuse."""

    def __init__(
        self,
        *,
        repository: IdempotencyRepository,
        clock: Clock | None = None,
        ttl_seconds: int = 86400,
    ) -> None:
        self._repository = repository
        self._clock = clock or SystemClock()
        self._ttl_seconds = ttl_seconds

    def execute(
        self,
        *,
        user_id: str,
        operation: str,
        client_key: str | None,
        request_payload: dict[str, Any],
        action: Callable[[], tuple[int, dict[str, Any]]],
    ) -> tuple[int, dict[str, Any], bool]:
        """Run action idempotently if client_key is provided."""
        if client_key is None:
            status_code, body = action()
            return status_code, body, False

        scoped_key = build_scoped_idempotency_key(user_id, operation, client_key)
        request_hash = compute_request_hash(request_payload)

        existing = self._repository.get_by_key(scoped_key)
        if existing is not None:
            return self._resolve_existing(existing, request_hash)

        status_code, body = action()
        now = self._clock.utc_now()
        record = IdempotencyRecord(
            idempotency_key=scoped_key,
            user_id=user_id,
            operation=operation,
            request_hash=request_hash,
            status_code=status_code,
            response_snapshot=body,
            created_at=self._clock.utc_now_iso(),
            expires_at_epoch=int(now.timestamp()) + self._ttl_seconds,
        )
        race_winner = self._repository.save_if_absent(record)
        if race_winner is not None:
            return self._resolve_existing(race_winner, request_hash)
        return status_code, body, False

    @staticmethod
    def _resolve_existing(
        existing: IdempotencyRecord,
        request_hash: str,
    ) -> tuple[int, dict[str, Any], bool]:
        if existing.request_hash != request_hash:
            raise ConflictError(
                "Idempotency-Key was already used with a different request payload.",
                code="IDEMPOTENCY_KEY_REUSED",
            )
        return existing.status_code, existing.response_snapshot, True
