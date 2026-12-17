"""Unit tests for IdempotencyService replay, conflict, and expiry behavior."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.repositories.memory_idempotency_repository import InMemoryIdempotencyRepository
from src.services.idempotency_service import IdempotencyService, validate_idempotency_key
from src.shared.clock import FrozenClock
from src.shared.errors import ConflictError, ValidationAppError


def test_idempotency_replays_matching_payload_and_rejects_mismatch() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    repo = InMemoryIdempotencyRepository(clock=clock)
    service = IdempotencyService(repository=repo, clock=clock, ttl_seconds=600)

    calls = 0

    def create_action() -> tuple[int, dict[str, object]]:
        nonlocal calls
        calls += 1
        return 201, {"journey_id": f"jrn-{calls}"}

    status_1, body_1, replayed_1 = service.execute(
        user_id="user-1",
        operation="create_journey",
        client_key="key-abc",
        request_payload={"destination": "Home"},
        action=create_action,
    )
    status_2, body_2, replayed_2 = service.execute(
        user_id="user-1",
        operation="create_journey",
        client_key="key-abc",
        request_payload={"destination": "Home"},
        action=create_action,
    )

    assert status_1 == 201
    assert replayed_1 is False
    assert status_2 == 201
    assert body_2 == body_1
    assert replayed_2 is True
    assert calls == 1

    with pytest.raises(ConflictError) as exc_info:
        service.execute(
            user_id="user-1",
            operation="create_journey",
            client_key="key-abc",
            request_payload={"destination": "Office"},
            action=create_action,
        )
    assert exc_info.value.code == "IDEMPOTENCY_KEY_REUSED"

    # Different user with same key does not collide.
    _, body_other, replayed_other = service.execute(
        user_id="user-2",
        operation="create_journey",
        client_key="key-abc",
        request_payload={"destination": "Office"},
        action=create_action,
    )
    assert replayed_other is False
    assert body_other["journey_id"] == "jrn-2"


def test_idempotency_key_expires_after_ttl() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    service = IdempotencyService(
        repository=InMemoryIdempotencyRepository(clock=clock),
        clock=clock,
        ttl_seconds=300,
    )

    _, first, _ = service.execute(
        user_id="u-1",
        operation="op",
        client_key="k-1",
        request_payload={"x": 1},
        action=lambda: (201, {"n": 1}),
    )
    assert first == {"n": 1}

    clock.advance(301)
    _, second, replayed = service.execute(
        user_id="u-1",
        operation="op",
        client_key="k-1",
        request_payload={"x": 2},
        action=lambda: (201, {"n": 2}),
    )
    assert replayed is False
    assert second == {"n": 2}


def test_validate_idempotency_key_enforces_required_and_length() -> None:
    with pytest.raises(ValidationAppError, match="required"):
        validate_idempotency_key(None, required=True)
    with pytest.raises(ValidationAppError, match="128"):
        validate_idempotency_key("x" * 129, required=True)
    assert validate_idempotency_key(None, required=False) is None
