"""Unit tests for NotificationService outbox deduplication, retries, and DLQ failure paths."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from src.handlers.outbox_dispatcher import outbox_handler
from src.integrations.interfaces import NotificationDispatchRequest, NotificationDispatchResult
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
)
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.journey import CreateJourneyRequest
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_outbox_repository import InMemoryNotificationOutboxRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.contact_service import ContactService
from src.services.journey_service import JourneyService
from src.services.notification_service import NotificationService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock
from src.shared.config import Settings


def _setup(
    provider: MockNotificationProvider | None = None,
) -> tuple[
    JourneyService,
    InMemoryJourneyRepository,
    NotificationService,
    InMemoryNotificationOutboxRepository,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
    FrozenClock,
    str,
    str,
]:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    outbox_repo = InMemoryNotificationOutboxRepository()
    mock_provider = provider or MockNotificationProvider()
    queue = MockOutboxQueueAdapter()

    contact_service = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    user = AuthenticatedUser(user_id="u-1", email="asha@example.com", display_name="Asha")
    verified = contact_service.create_contact(
        user.user_id,
        CreateContactRequest(name="Priya", email="p@example.com", notification_channels=["EMAIL"]),
    )
    contact_service.verify_contact(
        user.user_id,
        verified.contact_id,
        VerifyContactRequest(code="123456"),
    )

    notif_service = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=queue,
        provider=mock_provider,
        clock=clock,
        max_attempts=3,
    )
    journey_service = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        clock=clock,
    )
    journey = journey_service.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[verified.contact_id],
        ),
    )
    return (
        journey_service,
        journey_repo,
        notif_service,
        outbox_repo,
        mock_provider,
        queue,
        clock,
        journey.journey_id,
        verified.contact_id,
    )


def test_duplicate_event_creates_single_outbox_and_sends_once() -> None:
    journey_service, journey_repo, notif_service, outbox_repo, provider, queue, _, journey_id, _ = (
        _setup()
    )
    journey = journey_repo.get_by_id(journey_id)
    assert journey is not None

    ids_1 = notif_service.queue_for_verified_contacts(
        journey,
        event_id="evt-same",
        template_key="ESCALATION_MISSED_CHECKIN",
        payload_extra={"escalation_level": 1},
    )
    ids_2 = notif_service.queue_for_verified_contacts(
        journey,
        event_id="evt-same",
        template_key="ESCALATION_MISSED_CHECKIN",
        payload_extra={"escalation_level": 1},
    )

    assert len(ids_1) == 1
    assert ids_1 == ids_2
    assert len(outbox_repo.list_by_journey(journey_id)) == 1
    assert len(queue.queued_items) == 2  # Replay enqueued safely while still PENDING

    sqs_event = {
        "Records": [
            {"messageId": "msg-1", "body": json.dumps({"notification_id": ids_1[0]})},
            {"messageId": "msg-2", "body": json.dumps({"notification_id": ids_1[0]})},
        ]
    }
    resp = outbox_handler(
        sqs_event,
        notification_service=notif_service,
        settings=Settings.model_validate({"app_env": "local"}),
    )
    assert resp == {"batchItemFailures": []}
    assert len(provider.sent_requests) == 1
    stored = outbox_repo.get_by_id(ids_1[0])
    assert stored is not None
    assert stored.status == "SENT"


def test_retry_and_exhaustion_records_failure_and_returns_batch_failure() -> None:
    provider = MockNotificationProvider(fail_next=True)
    _, journey_repo, notif_service, outbox_repo, _, _, _, journey_id, _ = _setup(provider)
    journey = journey_repo.get_by_id(journey_id)
    assert journey is not None

    ids = notif_service.queue_for_verified_contacts(
        journey,
        event_id="evt-retry",
        template_key="ESCALATION_MISSED_CHECKIN",
    )
    nid = ids[0]

    # Attempt 1 fails -> SQS batchItemFailures returns msg-1 for retry.
    res_1 = outbox_handler(
        {"Records": [{"messageId": "msg-1", "body": json.dumps({"notification_id": nid})}]},
        notification_service=notif_service,
        settings=Settings.model_validate({"app_env": "local"}),
    )
    assert res_1 == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
    after_1 = outbox_repo.get_by_id(nid)
    assert after_1 is not None
    assert after_1.status == "FAILED"
    assert after_1.attempt_count == 1
    assert after_1.last_error_code == "MOCK_TRANSIENT_FAILURE"

    # Attempt 2 succeeds -> batchItemFailures empty, status SENT.
    res_2 = outbox_handler(
        {"Records": [{"messageId": "msg-1", "body": json.dumps({"notification_id": nid})}]},
        notification_service=notif_service,
        settings=Settings.model_validate({"app_env": "local"}),
    )
    assert res_2 == {"batchItemFailures": []}
    after_2 = outbox_repo.get_by_id(nid)
    assert after_2 is not None
    assert after_2.status == "SENT"
    assert after_2.attempt_count == 2


def test_exhausted_retries_emit_audit_failure_event_and_route_to_dlq() -> None:
    class _AlwaysFailProvider(MockNotificationProvider):
        def send(self, request: NotificationDispatchRequest) -> NotificationDispatchResult:
            del request
            raise RuntimeError("upstream gateway timeout")

    journey_service, journey_repo, notif_service, outbox_repo, _, _, _, journey_id, _ = _setup(
        _AlwaysFailProvider()
    )
    journey = journey_repo.get_by_id(journey_id)
    assert journey is not None

    nid = notif_service.queue_for_verified_contacts(
        journey,
        event_id="evt-dlq",
        template_key="ESCALATION_MISSED_CHECKIN",
    )[0]

    for _ in range(3):
        resp = outbox_handler(
            {"Records": [{"messageId": "msg-dlq", "body": json.dumps({"notification_id": nid})}]},
            notification_service=notif_service,
            settings=Settings.model_validate({"app_env": "local"}),
        )
        assert resp == {"batchItemFailures": [{"itemIdentifier": "msg-dlq"}]}

    # 4th delivery after max_attempts=3 is refused -> SQS moves message to DLQ.
    resp_4 = outbox_handler(
        {"Records": [{"messageId": "msg-dlq", "body": json.dumps({"notification_id": nid})}]},
        notification_service=notif_service,
        settings=Settings.model_validate({"app_env": "local"}),
    )
    assert resp_4 == {"batchItemFailures": [{"itemIdentifier": "msg-dlq"}]}

    stored = outbox_repo.get_by_id(nid)
    assert stored is not None
    assert stored.status == "FAILED"
    assert stored.attempt_count == 3

    events = journey_service.list_journey_events("u-1", journey_id)
    assert any(e.event_type == "NOTIFICATION_DISPATCH_FAILED" for e in events)
