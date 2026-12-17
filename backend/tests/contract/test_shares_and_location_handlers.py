"""Contract tests for M7 location, consent, share management, and public share handlers."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from src.handlers.journeys import journeys_handler
from src.handlers.public_shares import public_share_handler
from src.integrations.mocks import MockContactVerificationAdapter, MockSchedulerAdapter
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.repositories.memory_checkin_repository import InMemoryCheckInRepository
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_idempotency_repository import InMemoryIdempotencyRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_location_repository import InMemoryLocationRepository
from src.repositories.memory_share_repository import InMemoryShareRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.checkin_service import CheckInService
from src.services.contact_service import ContactService
from src.services.idempotency_service import IdempotencyService
from src.services.journey_service import JourneyService
from src.services.location_service import LocationService
from src.services.share_service import ShareService
from src.shared.clock import FrozenClock
from src.shared.config import Settings


def _auth_event(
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
            "requestId": "req-m7-1",
            "http": {"method": method, "path": path},
            "authorizer": {"jwt": {"claims": {"sub": sub, "email": "asha@example.com"}}},
        },
    }


def _public_event(token: str) -> dict[str, object]:
    return {
        "version": "2.0",
        "routeKey": "GET /api/v1/public/shares/{token}",
        "rawPath": f"/api/v1/public/shares/{token}",
        "headers": {},
        "pathParameters": {"token": token},
        "requestContext": {
            "requestId": "req-pub-1",
            "http": {"method": "GET", "path": f"/api/v1/public/shares/{token}"},
        },
    }


def test_location_and_share_end_to_end_contracts() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 20, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    checkin_repo = InMemoryCheckInRepository(journey_repository=journey_repo)
    location_repo = InMemoryLocationRepository(clock=clock)
    share_repo = InMemoryShareRepository()

    contact_service = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    contact = contact_service.create_contact(
        "user-1",
        CreateContactRequest(name="Priya", email="p@example.com", notification_channels=["EMAIL"]),
    )
    contact_service.verify_contact(
        "user-1", contact.contact_id, VerifyContactRequest(code="123456")
    )

    journey_service = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        clock=clock,
    )
    checkin_service = CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        scheduler=MockSchedulerAdapter(),
        clock=clock,
    )
    idempotency_service = IdempotencyService(
        repository=InMemoryIdempotencyRepository(),
        clock=clock,
    )
    location_service = LocationService(
        journey_repository=journey_repo,
        location_repository=location_repo,
        clock=clock,
    )
    share_service = ShareService(
        share_repository=share_repo,
        journey_repository=journey_repo,
        location_repository=location_repo,
        clock=clock,
    )
    settings = Settings()

    create_resp = journeys_handler(
        _auth_event(
            "POST",
            "/api/v1/journeys",
            headers={"Idempotency-Key": "idem-m7-1"},
            body={
                "origin_label": "Campus",
                "destination_label": "Hostel",
                "expected_arrival_at": (clock.utc_now() + timedelta(hours=1)).isoformat(),
                "checkin_interval_seconds": 900,
                "grace_period_seconds": 180,
                "contact_ids": [contact.contact_id],
                "location_sharing_enabled": False,
                "start_immediately": True,
            },
        ),
        journey_service=journey_service,
        checkin_service=checkin_service,
        idempotency_service=idempotency_service,
        location_service=location_service,
        share_service=share_service,
        settings=settings,
    )
    assert create_resp["statusCode"] == 201
    journey_id = json.loads(create_resp["body"])["journey_id"]

    # Location rejected until consent enabled.
    denied_loc = journeys_handler(
        _auth_event(
            "POST",
            f"/api/v1/journeys/{journey_id}/location",
            body={
                "latitude": 12.9716,
                "longitude": 77.5946,
                "accuracy_meters": 10.0,
                "recorded_at": clock.utc_now_iso(),
            },
            path_params={"id": journey_id},
        ),
        journey_service=journey_service,
        checkin_service=checkin_service,
        idempotency_service=idempotency_service,
        location_service=location_service,
        share_service=share_service,
        settings=settings,
    )
    assert denied_loc["statusCode"] == 409

    # Enable consent -> ingest location -> create share -> fetch unauthenticated public view.
    consent_resp = journeys_handler(
        _auth_event(
            "PATCH",
            f"/api/v1/journeys/{journey_id}/location-consent",
            body={"enabled": True},
            path_params={"id": journey_id},
        ),
        journey_service=journey_service,
        checkin_service=checkin_service,
        idempotency_service=idempotency_service,
        location_service=location_service,
        share_service=share_service,
        settings=settings,
    )
    assert consent_resp["statusCode"] == 200
    assert json.loads(consent_resp["body"])["location_sharing_enabled"] is True

    loc_resp = journeys_handler(
        _auth_event(
            "POST",
            f"/api/v1/journeys/{journey_id}/location",
            body={
                "latitude": 12.9716,
                "longitude": 77.5946,
                "accuracy_meters": 10.0,
                "recorded_at": clock.utc_now_iso(),
            },
            path_params={"id": journey_id},
        ),
        journey_service=journey_service,
        checkin_service=checkin_service,
        idempotency_service=idempotency_service,
        location_service=location_service,
        share_service=share_service,
        settings=settings,
    )
    assert loc_resp["statusCode"] == 200

    share_resp = journeys_handler(
        _auth_event(
            "POST",
            f"/api/v1/journeys/{journey_id}/shares",
            body={
                "expires_in_seconds": 3600,
                "include_location": True,
                "include_destination": True,
            },
            path_params={"id": journey_id},
        ),
        journey_service=journey_service,
        checkin_service=checkin_service,
        idempotency_service=idempotency_service,
        location_service=location_service,
        share_service=share_service,
        settings=settings,
    )
    assert share_resp["statusCode"] == 201
    share_body = json.loads(share_resp["body"])
    token = share_body["token"]
    share_id = share_body["share_id"]

    public_resp = public_share_handler(
        _public_event(token),
        share_service=share_service,
        settings=settings,
    )
    assert public_resp["statusCode"] == 200
    public_body = json.loads(public_resp["body"])
    assert public_body["destination_label"] == "Hostel"
    assert public_body["location"]["latitude"] == 12.9716
    assert "journey_id" not in public_body

    list_resp = journeys_handler(
        _auth_event("GET", f"/api/v1/journeys/{journey_id}/shares", path_params={"id": journey_id}),
        journey_service=journey_service,
        checkin_service=checkin_service,
        idempotency_service=idempotency_service,
        location_service=location_service,
        share_service=share_service,
        settings=settings,
    )
    assert list_resp["statusCode"] == 200
    assert len(json.loads(list_resp["body"])["items"]) == 1

    revoke_resp = journeys_handler(
        _auth_event(
            "DELETE",
            f"/api/v1/journeys/{journey_id}/shares/{share_id}",
            path_params={"id": journey_id, "shareId": share_id},
        ),
        journey_service=journey_service,
        checkin_service=checkin_service,
        idempotency_service=idempotency_service,
        location_service=location_service,
        share_service=share_service,
        settings=settings,
    )
    assert revoke_resp["statusCode"] == 200
    assert json.loads(revoke_resp["body"])["revoked"] is True

    revoked_public = public_share_handler(
        _public_event(token),
        share_service=share_service,
        settings=settings,
    )
    assert revoked_public["statusCode"] == 404
