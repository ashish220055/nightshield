"""DynamoDB implementation of NotificationOutboxRepository."""

from __future__ import annotations

from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from src.models.notification import NotificationOutboxItem
from src.shared.errors import ConflictError


class DynamoNotificationOutboxRepository:
    """Persist, query, and conditionally claim NotificationOutbox records."""

    def __init__(self, table_name: str, *, client: Any | None = None, region: str = "ap-south-1"):
        self._table_name = table_name
        self._dynamodb = client or boto3.resource("dynamodb", region_name=region)
        self._table = self._dynamodb.Table(table_name)

    def create_if_absent(self, item: NotificationOutboxItem) -> bool:
        try:
            self._table.put_item(
                Item=item.model_dump(exclude_none=True),
                ConditionExpression="attribute_not_exists(notification_id)",
            )
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise

    def get_by_id(self, notification_id: str) -> NotificationOutboxItem | None:
        response = self._table.get_item(
            Key={"notification_id": notification_id},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return NotificationOutboxItem.model_validate(item) if item else None

    def list_by_journey(self, journey_id: str) -> list[NotificationOutboxItem]:
        response = self._table.query(
            IndexName="JourneyNotificationsIndex",
            KeyConditionExpression=Key("journey_id").eq(journey_id),
            ScanIndexForward=True,
        )
        return [NotificationOutboxItem.model_validate(item) for item in response.get("Items", [])]

    def claim_for_sending(
        self,
        notification_id: str,
        *,
        max_attempts: int,
        now_iso: str,
    ) -> NotificationOutboxItem | None:
        try:
            response = self._table.update_item(
                Key={"notification_id": notification_id},
                UpdateExpression=(
                    "SET #st = :sending, attempt_count = attempt_count + :inc, updated_at = :now"
                ),
                ConditionExpression=(
                    "attribute_exists(notification_id) AND "
                    "(#st = :pending OR (#st = :failed AND attempt_count < :max_attempts))"
                ),
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues={
                    ":sending": "SENDING",
                    ":pending": "PENDING",
                    ":failed": "FAILED",
                    ":inc": 1,
                    ":max_attempts": max_attempts,
                    ":now": now_iso,
                },
                ReturnValues="ALL_NEW",
            )
            return NotificationOutboxItem.model_validate(response["Attributes"])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return None
            raise

    def mark_sent(
        self,
        notification_id: str,
        *,
        provider_message_id: str | None,
        updated_at: str,
    ) -> NotificationOutboxItem:
        set_clauses = ["#st = :sent", "updated_at = :now"]
        values: dict[str, Any] = {
            ":sent": "SENT",
            ":sending": "SENDING",
            ":now": updated_at,
        }
        if provider_message_id:
            set_clauses.append("provider_message_id = :mid")
            values[":mid"] = provider_message_id

        try:
            response = self._table.update_item(
                Key={"notification_id": notification_id},
                UpdateExpression=(
                    f"SET {', '.join(set_clauses)} REMOVE last_error_code, next_attempt_at"
                ),
                ConditionExpression="attribute_exists(notification_id) AND #st = :sending",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
            return NotificationOutboxItem.model_validate(response["Attributes"])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise ConflictError("Notification is not in SENDING state.") from exc
            raise

    def mark_failed(
        self,
        notification_id: str,
        *,
        error_code: str,
        next_attempt_at: str | None,
        updated_at: str,
    ) -> NotificationOutboxItem:
        set_clauses = [
            "#st = :failed",
            "last_error_code = :err",
            "updated_at = :now",
        ]
        values: dict[str, Any] = {
            ":failed": "FAILED",
            ":sending": "SENDING",
            ":err": error_code[:64],
            ":now": updated_at,
        }
        remove_clauses: list[str] = []
        if next_attempt_at:
            set_clauses.append("next_attempt_at = :next_at")
            values[":next_at"] = next_attempt_at
        else:
            remove_clauses.append("next_attempt_at")

        expr = f"SET {', '.join(set_clauses)}"
        if remove_clauses:
            expr = f"{expr} REMOVE {', '.join(remove_clauses)}"

        try:
            response = self._table.update_item(
                Key={"notification_id": notification_id},
                UpdateExpression=expr,
                ConditionExpression="attribute_exists(notification_id) AND #st = :sending",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
            return NotificationOutboxItem.model_validate(response["Attributes"])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise ConflictError("Notification is not in SENDING state.") from exc
            raise
