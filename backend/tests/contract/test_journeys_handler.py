"""Contract tests for JWT-protected /api/v1/journeys handlers."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from src.handlers.journeys import journeys_handler
from src.integrations.mocks import MockContactVerificationAdapter
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_idempotency_repository import InMemoryIdempotencyRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.contact_service import ContactService
from src.services.idempotency_service import IdempotencyService
from src.services.journey_service import JourneyService
from src.shared.clock import FrozenClock
from src.shared.config import Settings


def _event(
    method: str,
    path: str,
    *,
    sub: str = "user-1",
    body: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
    path_params: dict[str, str] | None = None,
) -> dict[str, object]:
    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "headers": headers or {},
        "pathParameters": path_params or {},
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {
            "requestId": "req-jrn-1",
            "http": {"method": method, "path": path},
            "authorizer": {"jwt": {"claims": {"sub": sub, "email": "asha@example.com"}}},
        },
    }


def _build_services() -> tuple[JourneyService, IdempotencyService, str]:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    contact_service = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    created = contact_service.create_contact(
        "user-1",
        CreateContactRequest(name="Priya", email="p@example.com", notification_channels=["EMAIL"]),
    )
    contact_service.verify_contact(
        "user-1", created.contact_id, VerifyContactRequest(code="123456")
    )

    journey_service = JourneyService(
        journey_repository=InMemoryJourneyRepository(user_repository=user_repo),
        user_repository=user_repo,
        contact_repository=contact_repo,
        clock=clock,
    )
    idempotency_service = IdempotencyService(
        repository=InMemoryIdempotencyRepository(clock=clock),
        clock=clock,
    )
    return journey_service, idempotency_service, created.contact_id


def test_journeys_handler_create_replay_list_and_safe_arrival() -> None:
    journey_service, idem_service, contact_id = _build_services()
    settings = Settings.model_validate({"app_env": "dev"})

    payload: dict[str, object] = {
        "destination_label": "Home - Indiranagar",
        "expected_arrival_at": "2026-12-17T19:00:00Z",
        "checkin_interval_seconds": 900,
        "grace_period_seconds": 180,
        "contact_ids": [contact_id],
        "start_immediately": True,
    }

    missing_key_resp = journeys_handler(
        _event("POST", "/api/v1/journeys", body=payload),
        journey_service=journey_service,
        idempotency_service=idem_service,
        settings=settings,
    )
    assert missing_key_resp["statusCode"] == 422

    first_resp = journeys_handler(
        _event("POST", "/api/v1/journeys", body=payload, headers={"Idempotency-Key": "idem-1"}),
        journey_service=journey_service,
        idempotency_service=idem_service,
        settings=settings,
    )
    first_body = json.loads(first_resp["body"])
    assert first_resp["statusCode"] == 201
    assert first_body["status"] == "ACTIVE"

    replay_resp = journeys_handler(
        _event("POST", "/api/v1/journeys", body=payload, headers={"Idempotency-Key": "idem-1"}),
        journey_service=journey_service,
        idempotency_service=idem_service,
        settings=settings,
    )
    assert replay_resp["statusCode"] == 201
    assert json.loads(replay_resp["body"])["journey_id"] == first_body["journey_id"]

    mismatch_resp = journeys_handler(
        _event(
            "POST",
            "/api/v1/journeys",
            body={**payload, "destination_label": "Changed"},
            headers={"Idempotency-Key": "idem-1"},
        ),
        journey_service=journey_service,
        idempotency_service=idem_service,
        settings=settings,
    )
    assert mismatch_resp["statusCode"] == 409
    assert json.loads(mismatch_resp["body"])["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"

    list_resp = journeys_handler(
        _event("GET", "/api/v1/journeys"),
        journey_service=journey_service,
        idempotency_service=idem_service,
        settings=settings,
    )
    assert list_resp["statusCode"] == 200
    assert len(json.loads(list_resp["body"])["items"]) == 1

    jid = first_body["journey_id"]
    safe_resp = journeys_handler(
        _event("POST", f"/api/v1/journeys/{jid}/safe-arrival", path_params={"id": jid}),
        journey_service=journey_service,
        idempotency_service=idem_service,
        settings=settings,
    )
    assert safe_resp["statusCode"] == 200
    assert json.loads(safe_resp["body"])["status"] == "SAFE"

    events_resp = journeys_handler(
        _event("GET", f"/api/v1/journeys/{jid}/events", path_params={"id": jid}),
        journey_service=journey_service,
        idempotency_service=idem_service,
        settings=settings,
    )
    assert events_resp["statusCode"] == 200
    assert len(json.loads(events_resp["body"])["items"]) == 2
