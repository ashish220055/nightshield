"""Contract tests for escalation handler, outbox dispatcher, and GET /notifications."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from src.domain.escalation_policy import EscalationPolicy
from src.handlers.journeys import journeys_handler
from src.handlers.outbox_dispatcher import outbox_handler
from src.handlers.scheduler_events import escalation_handler
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
    MockSchedulerAdapter,
)
from src.models.checkin import ScheduledEventPayload
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.journey import CreateJourneyRequest
from src.repositories.memory_checkin_repository import InMemoryCheckInRepository
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_idempotency_repository import InMemoryIdempotencyRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_outbox_repository import InMemoryNotificationOutboxRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.checkin_service import CheckInService
from src.services.contact_service import ContactService
from src.services.escalation_service import EscalationService
from src.services.idempotency_service import IdempotencyService
from src.services.journey_service import JourneyService
from src.services.notification_service import NotificationService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock
from src.shared.config import Settings


def test_escalation_to_outbox_and_notifications_history_contract() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    checkin_repo = InMemoryCheckInRepository(journey_repository=journey_repo)
    outbox_repo = InMemoryNotificationOutboxRepository()
    queue = MockOutboxQueueAdapter()
    provider = MockNotificationProvider()
    scheduler = MockSchedulerAdapter()

    contact_service = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    user = AuthenticatedUser(user_id="user-1", email="asha@example.com", display_name="Asha")
    contact = contact_service.create_contact(
        user.user_id,
        CreateContactRequest(name="Priya", email="p@example.com", notification_channels=["EMAIL"]),
    )
    contact_service.verify_contact(
        user.user_id,
        contact.contact_id,
        VerifyContactRequest(code="123456"),
    )

    notif_service = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=queue,
        provider=provider,
        clock=clock,
    )
    esc_service = EscalationService(
        journey_repository=journey_repo,
        notification_service=notif_service,
        scheduler=scheduler,
        clock=clock,
        policy=EscalationPolicy(max_escalation_level=3, step_interval_seconds=180),
    )
    checkin_service = CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        scheduler=scheduler,
        notification_service=notif_service,
        clock=clock,
    )
    journey_service = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        checkin_repository=checkin_repo,
        checkin_service=checkin_service,
        notification_service=notif_service,
        clock=clock,
    )
    idem_service = IdempotencyService(
        repository=InMemoryIdempotencyRepository(clock=clock),
        clock=clock,
    )

    journey = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=2),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact.contact_id],
        ),
    )
    assert journey.current_checkin is not None
    settings = Settings.model_validate({"app_env": "dev"})

    clock.advance(900)
    checkin_service.process_deadline_event(
        ScheduledEventPayload(
            event_id="dl-1",
            journey_id=journey.journey_id,
            checkin_id=journey.current_checkin.checkin_id,
            expected_journey_version=1,
            event_type="CHECKIN_DEADLINE",
            scheduled_for=journey.current_checkin.due_at,
        )
    )

    clock.advance(180)
    esc_resp = escalation_handler(
        {
            "event_id": "esc-1",
            "journey_id": journey.journey_id,
            "checkin_id": journey.current_checkin.checkin_id,
            "expected_journey_version": 2,
            "event_type": "ESCALATION_STEP",
            "scheduled_for": clock.utc_now_iso(),
        },
        escalation_service=esc_service,
        settings=settings,
    )
    assert esc_resp["processed"] is True
    assert len(queue.queued_items) == 1

    notif_id, _ = queue.queued_items[0]
    sqs_res = outbox_handler(
        {"Records": [{"messageId": "m-1", "body": json.dumps({"notification_id": notif_id})}]},
        notification_service=notif_service,
        settings=settings,
    )
    assert sqs_res == {"batchItemFailures": []}

    api_resp = journeys_handler(
        {
            "version": "2.0",
            "rawPath": f"/api/v1/journeys/{journey.journey_id}/notifications",
            "pathParameters": {"id": journey.journey_id},
            "requestContext": {
                "requestId": "req-notif-1",
                "http": {
                    "method": "GET",
                    "path": f"/api/v1/journeys/{journey.journey_id}/notifications",
                },
                "authorizer": {"jwt": {"claims": {"sub": "user-1"}}},
            },
        },
        journey_service=journey_service,
        checkin_service=checkin_service,
        idempotency_service=idem_service,
        notification_service=notif_service,
        settings=settings,
    )
    body = json.loads(api_resp["body"])
    assert api_resp["statusCode"] == 200
    assert len(body["items"]) == 1
    assert body["items"][0]["status"] == "SENT"
    assert "p@example.com" not in api_resp["body"]
