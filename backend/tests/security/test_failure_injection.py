"""Failure-injection & recovery tests for Scheduler, DynamoDB, SNS/SQS, and runbook steps."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from botocore.exceptions import ClientError
from src.handlers.outbox_dispatcher import outbox_handler
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
    MockSchedulerAdapter,
)
from src.models.checkin import ScheduledEventPayload
from src.models.contact import CreateContactRequest, VerifyContactRequest
from src.models.journey import CreateJourneyRequest, TriggerSosRequest
from src.repositories.dynamo_journey_repository import DynamoJourneyRepository
from src.repositories.dynamo_outbox_repository import DynamoNotificationOutboxRepository
from src.repositories.memory_checkin_repository import InMemoryCheckInRepository
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_outbox_repository import InMemoryNotificationOutboxRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.checkin_service import CheckInService
from src.services.contact_service import ContactService
from src.services.escalation_service import EscalationService
from src.services.journey_service import JourneyService
from src.services.notification_service import NotificationService
from src.shared.auth import AuthenticatedUser
from src.shared.clock import FrozenClock
from src.shared.config import Settings
from src.shared.errors import ConflictError


class _FailingScheduler(MockSchedulerAdapter):
    def schedule_once(self, request: Any) -> str:
        raise RuntimeError("Injected EventBridge CreateSchedule outage")

    def delete_schedule(self, schedule_name: str) -> None:
        raise RuntimeError("Injected EventBridge DeleteSchedule outage")


class _FailingDynamoClient:
    def __init__(self, error_code: str, operation_name: str = "TransactWriteItems") -> None:
        self._error = ClientError(
            {"Error": {"Code": error_code, "Message": "Injected DynamoDB error"}},
            operation_name,
        )
        self.meta = self
        self.client = self

    def transact_write_items(self, **kwargs: Any) -> dict[str, Any]:
        del kwargs
        raise self._error

    def Table(self, name: str) -> _FailingDynamoTable:
        del name
        return _FailingDynamoTable(self._error)


class _FailingDynamoTable:
    def __init__(self, error: ClientError) -> None:
        self._error = error

    def update_item(self, **kwargs: Any) -> dict[str, Any]:
        del kwargs
        raise self._error

    def put_item(self, **kwargs: Any) -> dict[str, Any]:
        del kwargs
        raise self._error


def test_scheduler_outage_does_not_corrupt_journey_lifecycle_or_escalation() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 22, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    checkin_repo = InMemoryCheckInRepository(journey_repository=journey_repo)
    outbox_repo = InMemoryNotificationOutboxRepository()
    provider = MockNotificationProvider()

    contact_svc = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    user = AuthenticatedUser(user_id="u-fault-1", email="u@example.com")
    contact = contact_svc.create_contact(
        user.user_id,
        CreateContactRequest(name="Priya", email="p@example.com", notification_channels=["EMAIL"]),
    )
    contact_svc.verify_contact(
        user.user_id, contact.contact_id, VerifyContactRequest(code="123456")
    )

    failing_scheduler = _FailingScheduler()
    notification_svc = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=MockOutboxQueueAdapter(),
        provider=provider,
        clock=clock,
    )
    checkin_svc = CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        scheduler=failing_scheduler,
        notification_service=notification_svc,
        clock=clock,
    )
    escalation_svc = EscalationService(
        journey_repository=journey_repo,
        notification_service=notification_svc,
        scheduler=failing_scheduler,
        clock=clock,
    )
    journey_svc = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        checkin_repository=checkin_repo,
        checkin_service=checkin_svc,
        notification_service=notification_svc,
        clock=clock,
    )

    created = journey_svc.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Hostel",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[contact.contact_id],
            location_sharing_enabled=False,
            start_immediately=True,
        ),
    )
    assert created.status == "ACTIVE"
    assert created.current_checkin is not None

    # Deadline fires -> OVERDUE despite failing scheduler.
    clock.advance(905)
    deadline_res = checkin_svc.process_deadline_event(
        ScheduledEventPayload(
            event_id="evt-1",
            journey_id=created.journey_id,
            checkin_id=created.current_checkin.checkin_id,
            expected_journey_version=1,
            event_type="CHECKIN_DEADLINE",
            scheduled_for=created.current_checkin.due_at,
        )
    )
    assert deadline_res["journey_status"] == "OVERDUE"

    # Escalation fires even though follow-up schedule_once fails.
    esc_res = escalation_svc.process_escalation_event(
        ScheduledEventPayload(
            event_id="evt-esc-1",
            journey_id=created.journey_id,
            checkin_id=created.current_checkin.checkin_id,
            expected_journey_version=2,
            event_type="ESCALATION_STEP",
            scheduled_for=clock.utc_now_iso(),
        )
    )
    assert esc_res["processed"] is True
    assert esc_res["journey_status"] == "ESCALATING"

    # Runbook resolution: safe_arrival succeeds even when schedule deletion throws.
    safe = journey_svc.mark_safe_arrival(user.user_id, created.journey_id)
    assert safe.status == "SAFE"
    profile = user_repo.get_by_id(user.user_id)
    assert profile is not None
    assert profile.active_journey_id is None


def test_dynamodb_fault_injection_maps_conflicts_and_propagates_throttling() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 22, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo_mem = InMemoryJourneyRepository(user_repository=user_repo)
    journey_svc = JourneyService(
        journey_repository=journey_repo_mem,
        user_repository=user_repo,
        contact_repository=contact_repo,
        clock=clock,
    )
    del journey_svc

    # TransactionCanceledException maps cleanly to ConflictError.
    conflict_client = _FailingDynamoClient("TransactionCanceledException")
    repo_conflict = DynamoJourneyRepository(
        journeys_table_name="Journeys",
        journey_events_table_name="Events",
        users_table_name="Users",
        checkins_table_name="CheckIns",
        dynamodb_resource=conflict_client,
        dynamodb_client=conflict_client,
    )
    # Minimal objects for transition_journey call.
    from src.models.journey import Journey, JourneyEvent

    base_j = Journey(
        journey_id="j-1",
        user_id="u-1",
        status="ACTIVE",
        destination_label="Home",
        expected_arrival_at="2026-12-17T23:00:00Z",
        checkin_interval_seconds=900,
        grace_period_seconds=180,
        contact_ids=["c-1"],
        created_at="2026-12-17T22:00:00Z",
        updated_at="2026-12-17T22:00:00Z",
    )
    evt = JourneyEvent(
        journey_id="j-1",
        occurred_at_event_id="2026-12-17T22:00:00Z#e-1",
        event_id="e-1",
        event_type="SAFE_ARRIVAL",
        actor_type="TRAVELLER",
        summary="Safe",
        occurred_at="2026-12-17T22:00:00Z",
    )
    with pytest.raises(ConflictError):
        repo_conflict.transition_journey(
            journey_id="j-1",
            expected_version=1,
            expected_status="ACTIVE",
            updated_journey=base_j,
            event=evt,
        )

    throttle_client = _FailingDynamoClient("ProvisionedThroughputExceededException")
    repo_throttle = DynamoJourneyRepository(
        journeys_table_name="Journeys",
        journey_events_table_name="Events",
        users_table_name="Users",
        checkins_table_name="CheckIns",
        dynamodb_resource=throttle_client,
        dynamodb_client=throttle_client,
    )
    with pytest.raises(ClientError):
        repo_throttle.transition_journey(
            journey_id="j-1",
            expected_version=1,
            expected_status="ACTIVE",
            updated_journey=base_j,
            event=evt,
        )

    outbox_throttle = DynamoNotificationOutboxRepository(
        table_name="NotificationOutbox",
        client=_FailingDynamoClient("InternalServerError", operation_name="UpdateItem"),
    )
    with pytest.raises(ClientError):
        outbox_throttle.claim_for_sending(
            "n-1",
            max_attempts=3,
            now_iso="2026-12-17T22:00:00Z",
        )


def test_sns_and_sqs_partial_batch_failure_isolation_and_dlq_replay_runbook() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 22, 0, 0, tzinfo=UTC))
    user_repo = InMemoryUserRepository()
    contact_repo = InMemoryContactRepository()
    journey_repo = InMemoryJourneyRepository(user_repository=user_repo)
    checkin_repo = InMemoryCheckInRepository(journey_repository=journey_repo)
    outbox_repo = InMemoryNotificationOutboxRepository()
    queue = MockOutboxQueueAdapter()
    provider = MockNotificationProvider(fail_next=True)

    contact_svc = ContactService(
        contact_repository=contact_repo,
        user_repository=user_repo,
        verification_adapter=MockContactVerificationAdapter(),
        clock=clock,
        otp_generator=lambda: "123456",
    )
    user = AuthenticatedUser(user_id="u-dlq-1", email="u@example.com")
    c1 = contact_svc.create_contact(
        user.user_id,
        CreateContactRequest(name="Priya", email="p1@example.com", notification_channels=["EMAIL"]),
    )
    c2 = contact_svc.create_contact(
        user.user_id,
        CreateContactRequest(name="Riya", email="p2@example.com", notification_channels=["EMAIL"]),
    )
    contact_svc.verify_contact(user.user_id, c1.contact_id, VerifyContactRequest(code="123456"))
    contact_svc.verify_contact(user.user_id, c2.contact_id, VerifyContactRequest(code="123456"))

    notification_svc = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=queue,
        provider=provider,
        clock=clock,
        max_attempts=2,
    )
    journey_svc = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        checkin_repository=checkin_repo,
        notification_service=notification_svc,
        clock=clock,
    )
    created = journey_svc.create_journey(
        user,
        CreateJourneyRequest(
            destination_label="Home",
            expected_arrival_at=clock.utc_now() + timedelta(hours=1),
            checkin_interval_seconds=900,
            grace_period_seconds=180,
            contact_ids=[c1.contact_id, c2.contact_id],
            location_sharing_enabled=False,
            start_immediately=True,
        ),
    )
    journey_svc.trigger_sos(user.user_id, created.journey_id, TriggerSosRequest(confirmed=True))
    assert len(queue.queued_items) == 2
    n1, _ = queue.queued_items[0]
    n2, _ = queue.queued_items[1]

    # Batch 1: provider fails on first message only -> partial batch failure isolates msg-1!
    res = outbox_handler(
        {
            "Records": [
                {"messageId": "msg-1", "body": json.dumps({"notification_id": n1})},
                {"messageId": "msg-2", "body": json.dumps({"notification_id": n2})},
            ]
        },
        notification_service=notification_svc,
        settings=Settings(),
    )
    assert res == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
    rec2 = outbox_repo.get_by_id(n2)
    assert rec2 is not None and rec2.status == "SENT"

    # Runbook DLQ redrive step: once provider recovers, redriving msg-1 delivers cleanly.
    res_retry = outbox_handler(
        {"Records": [{"messageId": "msg-1", "body": json.dumps({"notification_id": n1})}]},
        notification_service=notification_svc,
        settings=Settings(),
    )
    assert res_retry == {"batchItemFailures": []}
    rec1 = outbox_repo.get_by_id(n1)
    assert rec1 is not None and rec1.status == "SENT" and rec1.attempt_count == 2
