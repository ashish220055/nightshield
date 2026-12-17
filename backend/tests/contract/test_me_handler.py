"""Contract tests for JWT-protected GET and PATCH /api/v1/me handler."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from src.handlers.me import get_me_handler
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.user_service import UserService
from src.shared.clock import FrozenClock
from src.shared.config import Settings


def _jwt_event(method: str, body: dict[str, object] | None = None) -> dict[str, object]:
    return {
        "version": "2.0",
        "routeKey": f"{method} /api/v1/me",
        "rawPath": "/api/v1/me",
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {
            "requestId": "req-me-1",
            "http": {"method": method, "path": "/api/v1/me"},
            "authorizer": {
                "jwt": {
                    "claims": {
                        "sub": "user-sub-001",
                        "email": "kavya@example.com",
                        "name": "Kavya",
                    }
                }
            },
        },
    }


def test_get_me_returns_200_with_valid_jwt_claims() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    service = UserService(repository=InMemoryUserRepository(), clock=clock)
    settings = Settings.model_validate({"app_env": "dev"})

    response = get_me_handler(_jwt_event("GET"), service=service, settings=settings)
    body = json.loads(response["body"])

    assert response["statusCode"] == 200
    assert body["user_id"] == "user-sub-001"
    assert body["display_name"] == "Kavya"
    assert body["email"] == "kavya@example.com"
    assert body["active_journey_id"] is None


def test_patch_me_updates_profile_and_rejects_invalid_timezone() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    service = UserService(repository=InMemoryUserRepository(), clock=clock)
    settings = Settings.model_validate({"app_env": "dev"})

    ok_resp = get_me_handler(
        _jwt_event("PATCH", {"display_name": "Kavya N", "timezone": "UTC"}),
        service=service,
        settings=settings,
    )
    ok_body = json.loads(ok_resp["body"])
    assert ok_resp["statusCode"] == 200
    assert ok_body["display_name"] == "Kavya N"
    assert ok_body["timezone"] == "UTC"

    bad_resp = get_me_handler(
        _jwt_event("PATCH", {"timezone": "Invalid/Zone"}),
        service=service,
        settings=settings,
    )
    bad_body = json.loads(bad_resp["body"])
    assert bad_resp["statusCode"] == 422
    assert bad_body["error"]["code"] == "VALIDATION_ERROR"


def test_get_me_rejects_unauthenticated_request_with_401() -> None:
    service = UserService(repository=InMemoryUserRepository())
    settings = Settings.model_validate({"app_env": "dev"})

    event = {
        "version": "2.0",
        "routeKey": "GET /api/v1/me",
        "rawPath": "/api/v1/me",
        "requestContext": {"requestId": "req-me-unauth"},
    }

    response = get_me_handler(event, service=service, settings=settings)
    body = json.loads(response["body"])

    assert response["statusCode"] == 401
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert body["error"]["request_id"] == "req-me-unauth"
