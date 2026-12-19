"""Contract tests for JWT-protected /api/v1/contacts handlers."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from src.handlers.contacts import build_default_contact_service, contacts_handler
from src.integrations.mocks import MockContactVerificationAdapter
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.contact_service import ContactService
from src.shared.clock import FrozenClock
from src.shared.config import Settings


def _auth_event(
    method: str,
    path: str,
    *,
    sub: str = "user-sub-1",
    body: dict[str, object] | None = None,
    path_params: dict[str, str] | None = None,
) -> dict[str, object]:
    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "pathParameters": path_params or {},
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {
            "requestId": "req-cnt-1",
            "http": {"method": method, "path": path},
            "authorizer": {"jwt": {"claims": {"sub": sub, "email": "u@example.com"}}},
        },
    }


def test_contacts_handler_end_to_end_contract() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    service = ContactService(
        contact_repository=InMemoryContactRepository(),
        user_repository=InMemoryUserRepository(),
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "778899",
    )
    settings = Settings.model_validate({"app_env": "dev"})

    create_resp = contacts_handler(
        _auth_event(
            "POST",
            "/api/v1/contacts",
            body={
                "name": "Aditi",
                "email": "aditi@example.com",
                "notification_channels": ["EMAIL"],
            },
        ),
        service=service,
        settings=settings,
    )
    created = json.loads(create_resp["body"])
    assert create_resp["statusCode"] == 201
    assert created["verification_status"] == "PENDING"
    assert "verification_code_hash" not in created
    assert "778899" not in create_resp["body"]

    contact_id = created["contact_id"]
    verify_resp = contacts_handler(
        _auth_event(
            "POST",
            f"/api/v1/contacts/{contact_id}/verify",
            body={"code": "778899"},
            path_params={"id": contact_id},
        ),
        service=service,
        settings=settings,
    )
    verified = json.loads(verify_resp["body"])
    assert verify_resp["statusCode"] == 200
    assert verified["verification_status"] == "VERIFIED"

    list_resp = contacts_handler(
        _auth_event("GET", "/api/v1/contacts"),
        service=service,
        settings=settings,
    )
    listed = json.loads(list_resp["body"])
    assert list_resp["statusCode"] == 200
    assert len(listed["items"]) == 1

    del_resp = contacts_handler(
        _auth_event(
            "DELETE",
            f"/api/v1/contacts/{contact_id}",
            path_params={"id": contact_id},
        ),
        service=service,
        settings=settings,
    )
    assert del_resp["statusCode"] == 200
    assert json.loads(del_resp["body"])["deleted"] is True


def test_contacts_handler_rejects_unauthenticated_and_invalid_payloads() -> None:
    service = ContactService(
        contact_repository=InMemoryContactRepository(),
        user_repository=InMemoryUserRepository(),
        verification_adapter=MockContactVerificationAdapter(),
    )
    settings = Settings.model_validate({"app_env": "dev"})

    unauth = contacts_handler(
        {"rawPath": "/api/v1/contacts", "requestContext": {"requestId": "req-unauth"}},
        service=service,
        settings=settings,
    )
    assert unauth["statusCode"] == 401

    bad = contacts_handler(
        _auth_event(
            "POST",
            "/api/v1/contacts",
            body={"name": "Bad", "notification_channels": ["SMS"]},
        ),
        service=service,
        settings=settings,
    )
    assert bad["statusCode"] == 422
    assert json.loads(bad["body"])["error"]["code"] == "VALIDATION_ERROR"


def test_build_default_contact_service_uses_dev_mock_otp_only_when_set() -> None:
    dev_settings = Settings.model_validate(
        {"app_env": "dev", "notification_provider": "mock", "dev_mock_contact_otp": "123456"}
    )
    dev_svc = build_default_contact_service(dev_settings)
    assert dev_svc._otp_generator() == "123456"

    default_settings = Settings.model_validate({"app_env": "prod", "notification_provider": "mock"})
    default_svc = build_default_contact_service(default_settings)
    generated = default_svc._otp_generator()
    assert len(generated) == 6 and generated.isdigit()
