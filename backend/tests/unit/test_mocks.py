"""Unit tests for local mock service adapters."""

from __future__ import annotations

from src.integrations.interfaces import NotificationDispatchRequest, ScheduledEventRequest
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
    MockSchedulerAdapter,
)


def test_mock_notification_provider_records_sent_and_simulates_failure() -> None:
    provider = MockNotificationProvider(fail_next=True)
    request = NotificationDispatchRequest(
        notification_id="notif-1",
        journey_id="jrn-1",
        recipient_contact_id="cnt-1",
        channel="SMS",
        destination="+919876543210",
        template_key="MISSED_CHECKIN",
        message_text="NightShield missed check-in notice.",
    )

    failed = provider.send(request)
    assert failed.accepted is False
    assert failed.error_code == "MOCK_TRANSIENT_FAILURE"
    assert provider.sent_requests == []

    succeeded = provider.send(request)
    assert succeeded.accepted is True
    assert succeeded.provider_message_id is not None
    assert len(provider.sent_requests) == 1


def test_mock_verification_adapter_masks_destination() -> None:
    adapter = MockContactVerificationAdapter()
    ref = adapter.send_challenge(
        contact_id="cnt-1",
        channel="SMS",
        destination="+919876543210",
        code="482910",
    )

    assert ref.startswith("mock-verify-")
    assert len(adapter.challenges) == 1
    assert adapter.challenges[0].destination_masked == "***3210"
    assert adapter.challenges[0].code == "482910"


def test_mock_scheduler_and_outbox_queue_record_operations() -> None:
    scheduler = MockSchedulerAdapter()
    arn = scheduler.schedule_once(
        ScheduledEventRequest(
            schedule_name="ns-jrn-1-chk-1",
            scheduled_for_iso="2026-12-17T18:15:00Z",
            event_id="evt-1",
            journey_id="jrn-1",
            checkin_id="chk-1",
            expected_journey_version=1,
            event_type="CHECKIN_DEADLINE",
        )
    )
    assert "ns-jrn-1-chk-1" in arn
    assert "ns-jrn-1-chk-1" in scheduler.schedules

    scheduler.delete_schedule("ns-jrn-1-chk-1")
    assert "ns-jrn-1-chk-1" not in scheduler.schedules

    queue = MockOutboxQueueAdapter()
    msg_id = queue.enqueue("notif-1", correlation_id="req-1")
    assert msg_id.startswith("mock-sqs-")
    assert queue.queued_items == [("notif-1", "req-1")]
