"""Contract tests for /api/v1/me/devices registration and deregistration routes."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from src.handlers.me import get_me_handler
from src.integrations.mocks import MockMobilePushAdapter
from src.repositories.memory_device_repository import InMemoryDeviceTokenRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.device_service import DeviceService
from src.services.user_service import UserService
from src.shared.clock import FrozenClock
from src.shared.config import Settings


def _device_event(
    method: str,
    path: str,
    *,
    sub: str | None = "user-1",
    body: dict[str, object] | None = None,
    path_params: dict[str, str] | None = None,
) -> dict[str, object]:
    claims = {"sub": sub, "email": "asha@example.com"} if sub else {}
    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "headers": {},
        "pathParameters": path_params or {},
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {
            "requestId": "req-dev-1",
            "http": {"method": method, "path": path},
            "authorizer": {"jwt": {"claims": claims}} if sub else {},
        },
    }


def test_devices_endpoints_register_and_deregister_without_token_leakage() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 23, 0, 0, tzinfo=UTC))
    user_svc = UserService(repository=InMemoryUserRepository(), clock=clock)
    device_repo = InMemoryDeviceTokenRepository()
    device_svc = DeviceService(
        device_repository=device_repo,
        push_adapter=MockMobilePushAdapter(),
        clock=clock,
    )
    settings = Settings()

    unauth = get_me_handler(
        _device_event(
            "POST",
            "/api/v1/me/devices",
            sub=None,
            body={
                "device_id": "android-dev-1",
                "platform": "ANDROID",
                "fcm_token": "tok-1234567890abcdef",
            },
        ),
        service=user_svc,
        device_service=device_svc,
        settings=settings,
    )
    assert unauth["statusCode"] == 401

    reg = get_me_handler(
        _device_event(
            "POST",
            "/api/v1/me/devices",
            body={
                "device_id": "android-dev-1",
                "platform": "ANDROID",
                "fcm_token": "secret-fcm-token-1234567890",
                "app_version": "0.1.0",
            },
        ),
        service=user_svc,
        device_service=device_svc,
        settings=settings,
    )
    assert reg["statusCode"] == 200
    assert "secret-fcm-token" not in reg["body"]
    assert "endpoint_arn" not in reg["body"]
    assert json.loads(reg["body"]) == {
        "device_id": "android-dev-1",
        "platform": "ANDROID",
        "enabled": True,
        "updated_at": "2026-12-17T23:00:00Z",
    }

    delete_resp = get_me_handler(
        _device_event(
            "DELETE",
            "/api/v1/me/devices/android-dev-1",
            path_params={"deviceId": "android-dev-1"},
        ),
        service=user_svc,
        device_service=device_svc,
        settings=settings,
    )
    assert delete_resp["statusCode"] == 200
    assert json.loads(delete_resp["body"]) == {"device_id": "android-dev-1", "deleted": True}
    assert device_repo.list_by_user("user-1") == []
