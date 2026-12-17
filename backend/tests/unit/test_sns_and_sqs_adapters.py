"""Unit tests for SNS and SQS adapters using stubbed boto3 clients."""

from __future__ import annotations

import json
from typing import Any

from src.integrations.interfaces import NotificationDispatchRequest
from src.integrations.sns_provider import SnsNotificationProvider
from src.integrations.sqs_queue import SqsOutboxQueueAdapter


class _FakeSqsClient:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send_message(self, QueueUrl: str, MessageBody: str) -> dict[str, Any]:
        self.sent.append({"QueueUrl": QueueUrl, "MessageBody": MessageBody})
        return {"MessageId": "sqs-msg-1"}

    def get_queue_attributes(self, **kwargs: Any) -> dict[str, Any]:
        del kwargs
        return {"Attributes": {"ApproximateNumberOfMessages": "0"}}


class _FakeSnsClient:
    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []

    def publish(self, **kwargs: Any) -> dict[str, Any]:
        self.published.append(kwargs)
        return {"MessageId": "sns-msg-1"}

    def get_topic_attributes(self, TopicArn: str) -> dict[str, Any]:
        del TopicArn
        return {"Attributes": {}}


def test_sqs_adapter_enqueues_and_checks_health() -> None:
    client = _FakeSqsClient()
    adapter = SqsOutboxQueueAdapter(
        queue_url="https://sqs.ap-south-1.amazonaws.com/0/q", client=client
    )

    msg_id = adapter.enqueue("notif-1", correlation_id="evt-1")
    assert msg_id == "sqs-msg-1"
    assert json.loads(client.sent[0]["MessageBody"]) == {
        "notification_id": "notif-1",
        "correlation_id": "evt-1",
    }
    assert adapter.health_check().status == "ok"


def test_sns_provider_blocks_real_sms_when_disabled_and_publishes_to_topic() -> None:
    sns_client = _FakeSnsClient()
    provider = SnsNotificationProvider(
        enable_real_sms=False,
        topic_arn="arn:aws:sns:ap-south-1:000000000000:alerts",
        client=sns_client,
    )

    sms_blocked = provider.send(
        NotificationDispatchRequest(
            notification_id="n-1",
            journey_id="j-1",
            recipient_contact_id="c-1",
            channel="SMS",
            destination="+919876543210",
            template_key="ESCALATION_MISSED_CHECKIN",
            message_text="Notice",
        )
    )
    assert sms_blocked.accepted is False
    assert sms_blocked.error_code == "REAL_SMS_DISABLED"

    email_topic_ok = provider.send(
        NotificationDispatchRequest(
            notification_id="n-2",
            journey_id="j-1",
            recipient_contact_id="c-1",
            channel="EMAIL",
            destination="p@example.com",
            template_key="ESCALATION_MISSED_CHECKIN",
            message_text="Notice",
        )
    )
    assert email_topic_ok.accepted is True
    assert email_topic_ok.provider_message_id == "sns-msg-1"
    assert provider.health_check().status == "ok"
