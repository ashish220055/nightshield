"""Contract tests for POST /api/v1/journeys/{id}/sos and false-alarm cancel flow."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from src.handlers.journeys import journeys_handler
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
from src.shared.clock import FrozenClock
from src.shared.config import Settings


def _event(
    method: str,
    path: str,
    *,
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
            "requestId": "req-sos-1",
            "http": {"method": method, "path": path},
            "authorizer": {"jwt": {"claims": {"sub": "user-1", "email": "asha@example.com"}}},
        },
    }


def test_sos_endpoint_is_idempotent_validates_confirmation_and_allows_false_alarm() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 21, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    checkin_repo = InMemoryCheckInRepository(journey_repository=journey_repo)
    outbox_repo = InMemoryNotificationOutboxRepository()
    queue = MockOutboxQueueAdapter()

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

    notification_service = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=queue,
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
        location_repository=InMemoryLocationRepository(clock=clock),
        clock=clock,
    )
    share_service = ShareService(
        share_repository=InMemoryShareRepository(),
        journey_repository=journey_repo,
        location_repository=InMemoryLocationRepository(clock=clock),
        clock=clock,
    )
    settings = Settings()

    create_resp = journeys_handler(
        _event(
            "POST",
            "/api/v1/journeys",
            headers={"Idempotency-Key": "create-1"},
            body={
                "destination_label": "Home",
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
        notification_service=notification_service,
        location_service=location_service,
        share_service=share_service,
        settings=settings,
    )
    journey_id = json.loads(create_resp["body"])["journey_id"]

    # Missing Idempotency-Key -> 422.
    missing_key = journeys_handler(
        _event(
            "POST",
            f"/api/v1/journeys/{journey_id}/sos",
            body={"confirmed": True},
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
    assert missing_key["statusCode"] == 422

    # confirmed=false -> 422.
    unconfirmed = journeys_handler(
        _event(
            "POST",
            f"/api/v1/journeys/{journey_id}/sos",
            headers={"Idempotency-Key": "sos-1"},
            body={"confirmed": False},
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
    assert unconfirmed["statusCode"] == 422

    # Confirmed SOS -> 200 ESCALATING.
    sos_resp = journeys_handler(
        _event(
            "POST",
            f"/api/v1/journeys/{journey_id}/sos",
            headers={"Idempotency-Key": "sos-2"},
            body={"confirmed": True, "note": "Need callback"},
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
    assert sos_resp["statusCode"] == 200
    assert json.loads(sos_resp["body"])["status"] == "ESCALATING"
    assert len(queue.queued_items) == 1

    # Replay same Idempotency-Key + same body -> 200 without duplicate alert.
    replay_resp = journeys_handler(
        _event(
            "POST",
            f"/api/v1/journeys/{journey_id}/sos",
            headers={"Idempotency-Key": "sos-2"},
            body={"confirmed": True, "note": "Need callback"},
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
    assert replay_resp["statusCode"] == 200
    assert json.loads(replay_resp["body"])["version"] == 2
    assert len(queue.queued_items) == 1

    # Same key with different payload -> 409 IDEMPOTENCY_KEY_REUSED.
    mismatch_resp = journeys_handler(
        _event(
            "POST",
            f"/api/v1/journeys/{journey_id}/sos",
            headers={"Idempotency-Key": "sos-2"},
            body={"confirmed": True, "note": "Different note"},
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
    assert mismatch_resp["statusCode"] == 409

    # False-alarm cancel -> 200 CANCELLED + queues ESCALATION_FALSE_ALARM.
    cancel_resp = journeys_handler(
        _event(
            "POST",
            f"/api/v1/journeys/{journey_id}/cancel",
            body={"reason": "False alarm - reached safely"},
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
    assert cancel_resp["statusCode"] == 200
    assert json.loads(cancel_resp["body"])["status"] == "CANCELLED"
    assert len(queue.queued_items) == 2
