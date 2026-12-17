"""Unit tests for DynamoNotificationOutboxRepository using stubbed boto3 table."""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError
from src.models.notification import NotificationOutboxItem
from src.repositories.dynamo_outbox_repository import DynamoNotificationOutboxRepository


class _FakeOutboxTable:
    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}

    def put_item(self, Item: dict[str, Any], ConditionExpression: str) -> None:
        assert ConditionExpression == "attribute_not_exists(notification_id)"
        nid = str(Item["notification_id"])
        if nid in self.items:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Exists"}},
                "PutItem",
            )
        self.items[nid] = dict(Item)

    def get_item(self, Key: dict[str, str], ConsistentRead: bool = False) -> dict[str, Any]:
        del ConsistentRead
        item = self.items.get(Key["notification_id"])
        return {"Item": item} if item else {}

    def query(self, **kwargs: Any) -> dict[str, Any]:
        del kwargs
        return {"Items": list(self.items.values())}

    def update_item(self, **kwargs: Any) -> dict[str, Any]:
        nid = kwargs["Key"]["notification_id"]
        item = self.items.get(nid)
        if not item:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Missing"}},
                "UpdateItem",
            )
        values = kwargs["ExpressionAttributeValues"]
        if ":sending" in values and ":sent" in values:
            if item["status"] != "SENDING":
                raise ClientError(
                    {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Bad"}},
                    "UpdateItem",
                )
            item["status"] = "SENT"
            item["provider_message_id"] = values.get(":mid")
            item["updated_at"] = values[":now"]
            return {"Attributes": item}

        if ":err" in values:
            item["status"] = "FAILED"
            item["last_error_code"] = values[":err"]
            item["updated_at"] = values[":now"]
            return {"Attributes": item}

        if item["status"] not in ("PENDING", "FAILED") or (
            item["status"] == "FAILED"
            and int(item["attempt_count"]) >= int(values[":max_attempts"])
        ):
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "NotClaimable"}},
                "UpdateItem",
            )
        item["status"] = "SENDING"
        item["attempt_count"] = int(item["attempt_count"]) + 1
        item["updated_at"] = values[":now"]
        return {"Attributes": item}


class _FakeResource:
    def __init__(self, table: _FakeOutboxTable) -> None:
        self._table = table

    def Table(self, name: str) -> _FakeOutboxTable:
        assert name == "nightshield-dev-notification-outbox"
        return self._table


def test_dynamo_outbox_repository_dedupes_claims_and_marks_sent() -> None:
    repo = DynamoNotificationOutboxRepository(
        "nightshield-dev-notification-outbox",
        client=_FakeResource(_FakeOutboxTable()),
    )
    item = NotificationOutboxItem(
        notification_id="notif-1",
        journey_id="jrn-1",
        user_id="u-1",
        event_id="evt-1",
        recipient_contact_id="cnt-1",
        channel="EMAIL",
        template_key="ESCALATION_MISSED_CHECKIN",
        created_at="2026-12-17T18:00:00Z",
        updated_at="2026-12-17T18:00:00Z",
    )

    assert repo.create_if_absent(item) is True
    assert repo.create_if_absent(item) is False
    assert len(repo.list_by_journey("jrn-1")) == 1

    claimed = repo.claim_for_sending("notif-1", max_attempts=3, now_iso="2026-12-17T18:01:00Z")
    assert claimed is not None
    assert claimed.attempt_count == 1
    assert repo.claim_for_sending("notif-1", max_attempts=3, now_iso="2026-12-17T18:01:01Z") is None

    sent = repo.mark_sent("notif-1", provider_message_id="mid-1", updated_at="2026-12-17T18:01:02Z")
    assert sent.status == "SENT"
