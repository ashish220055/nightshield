"""Contract tests for /api/v1/health/live and /api/v1/health/ready handlers."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from src.handlers.health import live_handler, ready_handler
from src.integrations.mocks import MockNotificationProvider
from src.services.health_service import HealthService
from src.shared.clock import FrozenClock
from src.shared.config import Settings


def _make_event(path: str, request_id: str = "req-test-1") -> dict[str, object]:
    return {
        "version": "2.0",
        "routeKey": f"GET {path}",
        "rawPath": path,
        "requestContext": {
            "requestId": request_id,
            "http": {"method": "GET", "path": path},
        },
    }


def test_live_handler_returns_200_contract() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    service = HealthService(settings=Settings.model_validate({}), clock=clock)

    response = live_handler(_make_event("/api/v1/health/live"), service=service)
    payload = json.loads(response["body"])

    assert response["statusCode"] == 200
    assert response["headers"]["Content-Type"] == "application/json"
    assert payload == {
        "status": "ok",
        "service": "nightshield-api",
        "environment": "local",
        "timestamp": "2026-12-17T18:00:00Z",
    }


def test_ready_handler_returns_200_when_dependencies_healthy() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    service = HealthService(
        settings=Settings.model_validate({}),
        clock=clock,
        dependencies=[MockNotificationProvider(healthy=True)],
    )

    response = ready_handler(_make_event("/api/v1/health/ready"), service=service)
    payload = json.loads(response["body"])

    assert response["statusCode"] == 200
    assert payload["status"] == "ok"
    assert len(payload["checks"]) == 1
    assert payload["checks"][0]["status"] == "ok"


def test_ready_handler_returns_503_when_dependency_degraded() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    service = HealthService(
        settings=Settings.model_validate({}),
        clock=clock,
        dependencies=[MockNotificationProvider(healthy=False)],
    )

    response = ready_handler(_make_event("/api/v1/health/ready", "req-degraded"), service=service)
    payload = json.loads(response["body"])

    assert response["statusCode"] == 503
    assert payload["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert payload["error"]["request_id"] == "req-degraded"
    assert payload["error"]["details"]["status"] == "degraded"
