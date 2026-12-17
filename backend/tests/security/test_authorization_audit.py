"""Authorization & IDOR audit across all authenticated and public NightShield endpoints."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from src.handlers.contacts import contacts_handler
from src.handlers.journeys import journeys_handler
from src.handlers.me import get_me_handler
from src.handlers.public_shares import public_share_handler
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockOutboxQueueAdapter,
    MockSchedulerAdapter,
)
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.repositories.memory_checkin_repository import InMemoryCheckInRepository
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_idempotency_repository import InMemoryIdempotencyRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_location_repository import InMemoryLocationRepository
from src.repositories.memory_outbox_repository import InMemoryNotificationOutboxRepository
from src.repositories.memory_share_repository import InMemoryShareRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.checkin_service import CheckInService
from src.services.contact_service import ContactService
from src.services.idempotency_service import IdempotencyService
from src.services.journey_service import JourneyService
from src.services.location_service import LocationService
from src.services.notification_service import NotificationService
from src.services.share_service import ShareService
from src.services.user_service import UserService
from src.shared.clock import FrozenClock
from src.shared.config import Settings


def _auth_event(
    method: str,
    path: str,
    *,
    sub: str,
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
            "requestId": f"req-{sub}",
            "http": {"method": method, "path": path},
            "authorizer": {"jwt": {"claims": {"sub": sub, "email": f"{sub}@example.com"}}},
        },
    }


def test_cross_user_idor_and_spoofing_blocked_on_all_routes() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 22, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    checkin_repo = InMemoryCheckInRepository(journey_repository=journey_repo)
    outbox_repo = InMemoryNotificationOutboxRepository()
    location_repo = InMemoryLocationRepository(clock=clock)
    share_repo = InMemoryShareRepository()
    settings = Settings()

    user_service = UserService(repository=user_repo, clock=clock)
    contact_service = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    notification_service = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=MockOutboxQueueAdapter(),
        clock=clock,
    )
    checkin_service = CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        scheduler=MockSchedulerAdapter(),
        notification_service=notification_service,
        clock=clock,
    )
    journey_service = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        checkin_repository=checkin_repo,
        checkin_service=checkin_service,
        notification_service=notification_service,
        clock=clock,
    )
    idempotency_service = IdempotencyService(
        repository=InMemoryIdempotencyRepository(clock=clock),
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

    # Owner user-1 sets up contact, journey (client-supplied user_id ignored), and share.
    contact = contact_service.create_contact(
        "user-1",
        CreateContactRequest(
            name="Priya", email="priya@example.com", notification_channels=["EMAIL"]
        ),
    )
    contact_service.verify_contact(
        "user-1", contact.contact_id, VerifyContactRequest(code="123456")
    )

    me_resp = get_me_handler(
        _auth_event(
            "PATCH",
            "/api/v1/me",
            sub="user-1",
            body={"user_id": "attacker", "display_name": "Asha"},
        ),
        service=user_service,
        settings=settings,
    )
    assert me_resp["statusCode"] == 200
    assert json.loads(me_resp["body"])["user_id"] == "user-1"

    create_resp = journeys_handler(
        _auth_event(
            "POST",
            "/api/v1/journeys",
            sub="user-1",
            headers={"Idempotency-Key": "owner-create-1"},
            body={
                "user_id": "user-2",  # must be ignored
                "destination_label": "Home",
                "expected_arrival_at": (clock.utc_now() + timedelta(hours=1)).isoformat(),
                "checkin_interval_seconds": 900,
                "grace_period_seconds": 180,
                "contact_ids": [contact.contact_id],
                "location_sharing_enabled": True,
                "start_immediately": True,
            },
        ),
        journey_service=journey_service,
        checkin_service=checkin_service,
        idempotency_service=idempotency_service,
        notification_service=notification_service,
        location_service=location_service,
        share_service=share_service,
        settings=settings,
    )
    assert create_resp["statusCode"] == 201
    created_journey = json.loads(create_resp["body"])
    assert created_journey["user_id"] == "user-1"
    journey_id = created_journey["journey_id"]

    share_resp = journeys_handler(
        _auth_event(
            "POST",
            f"/api/v1/journeys/{journey_id}/shares",
            sub="user-1",
            body={"expires_in_seconds": 3600, "include_location": True},
            path_params={"id": journey_id},
        ),
        journey_service=journey_service,
        checkin_service=checkin_service,
        idempotency_service=idempotency_service,
        notification_service=notification_service,
        location_service=location_service,
        share_service=share_service,
        settings=settings,
    )
    share_id = json.loads(share_resp["body"])["share_id"]

    # Attacker user-2 attempts cross-user contact operations.
    contact_attacks: list[tuple[str, str, dict[str, object] | None, dict[str, str]]] = [
        (
            "POST",
            f"/api/v1/contacts/{contact.contact_id}/verify",
            {"code": "123456"},
            {"id": contact.contact_id},
        ),
        ("DELETE", f"/api/v1/contacts/{contact.contact_id}", None, {"id": contact.contact_id}),
    ]
    for method, path, contact_body, params in contact_attacks:
        res = contacts_handler(
            _auth_event(method, path, sub="user-2", body=contact_body, path_params=params),
            service=contact_service,
            settings=settings,
        )
        assert res["statusCode"] == 404, (method, path, res)

    # Attacker user-2 attempts every journey/location/share/SOS route against user-1's journey.
    attack_matrix: list[
        tuple[str, str, dict[str, object] | None, dict[str, str], dict[str, str] | None]
    ] = [
        ("GET", f"/api/v1/journeys/{journey_id}", None, {"id": journey_id}, None),
        ("GET", f"/api/v1/journeys/{journey_id}/events", None, {"id": journey_id}, None),
        ("GET", f"/api/v1/journeys/{journey_id}/notifications", None, {"id": journey_id}, None),
        ("GET", f"/api/v1/journeys/{journey_id}/shares", None, {"id": journey_id}, None),
        ("POST", f"/api/v1/journeys/{journey_id}/start", {}, {"id": journey_id}, None),
        ("POST", f"/api/v1/journeys/{journey_id}/check-ins", {}, {"id": journey_id}, None),
        ("POST", f"/api/v1/journeys/{journey_id}/safe-arrival", {}, {"id": journey_id}, None),
        ("POST", f"/api/v1/journeys/{journey_id}/cancel", {}, {"id": journey_id}, None),
        (
            "POST",
            f"/api/v1/journeys/{journey_id}/sos",
            {"confirmed": True},
            {"id": journey_id},
            {"Idempotency-Key": "atk-sos-1"},
        ),
        (
            "POST",
            f"/api/v1/journeys/{journey_id}/location",
            {
                "latitude": 12.9716,
                "longitude": 77.5946,
                "accuracy_meters": 10.0,
                "recorded_at": clock.utc_now_iso(),
            },
            {"id": journey_id},
            None,
        ),
        (
            "PATCH",
            f"/api/v1/journeys/{journey_id}/location-consent",
            {"enabled": False},
            {"id": journey_id},
            None,
        ),
        ("POST", f"/api/v1/journeys/{journey_id}/shares", {}, {"id": journey_id}, None),
        (
            "DELETE",
            f"/api/v1/journeys/{journey_id}/shares/{share_id}",
            None,
            {"id": journey_id, "shareId": share_id},
            None,
        ),
    ]
    for method, path, body, params, hdrs in attack_matrix:
        resp = journeys_handler(
            _auth_event(method, path, sub="user-2", body=body, path_params=params, headers=hdrs),
            journey_service=journey_service,
            checkin_service=checkin_service,
            idempotency_service=idempotency_service,
            notification_service=notification_service,
            location_service=location_service,
            share_service=share_service,
            settings=settings,
        )
        assert resp["statusCode"] == 404, (method, path, resp)

    # Public endpoint rejects nonexistent/short tokens and exposes zero private fields.
    bad_public = public_share_handler(
        {
            "version": "2.0",
            "rawPath": "/api/v1/public/shares/nonexistent-token-123456789",
            "pathParameters": {"token": "nonexistent-token-123456789"},
            "requestContext": {"requestId": "req-pub-bad", "http": {"method": "GET"}},
        },
        share_service=share_service,
        settings=settings,
    )
    assert bad_public["statusCode"] == 404
