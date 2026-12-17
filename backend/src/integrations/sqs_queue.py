"""Amazon SQS adapter for enqueuing NotificationOutbox IDs."""

from __future__ import annotations

import json
from typing import Any

import boto3
from botocore.exceptions import ClientError

from src.models.health import DependencyCheck


class SqsOutboxQueueAdapter:
    """Enqueue notification outbox IDs to SQS for asynchronous dispatch."""

    def __init__(
        self,
        *,
        queue_url: str,
        client: Any | None = None,
        region: str = "ap-south-1",
    ) -> None:
        self._queue_url = queue_url
        self._client = client or boto3.client("sqs", region_name=region)

    def enqueue(self, notification_id: str, *, correlation_id: str) -> str:
        body = json.dumps(
            {
                "notification_id": notification_id,
                "correlation_id": correlation_id,
            }
        )
        response = self._client.send_message(
            QueueUrl=self._queue_url,
            MessageBody=body,
        )
        return str(response.get("MessageId", notification_id))

    def health_check(self) -> DependencyCheck:
        try:
            self._client.get_queue_attributes(
                QueueUrl=self._queue_url,
                AttributeNames=["ApproximateNumberOfMessages"],
            )
            return DependencyCheck(
                name="outbox_queue",
                status="ok",
                detail="SQS notification dispatch queue reachable.",
            )
        except ClientError:
            return DependencyCheck(
                name="outbox_queue",
                status="degraded",
                detail="Unable to inspect SQS notification dispatch queue.",
            )
