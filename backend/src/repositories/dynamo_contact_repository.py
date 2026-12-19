"""DynamoDB implementation of ContactRepository."""

from __future__ import annotations

from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from src.models.contact import NotificationChannel, TrustedContact
from src.shared.errors import ConflictError, NotFoundError


class DynamoContactRepository:
    """Persist and retrieve TrustedContact items in DynamoDB."""

    def __init__(self, table_name: str, *, client: Any | None = None, region: str = "ap-south-1"):
        self._table_name = table_name
        self._dynamodb = client or boto3.resource("dynamodb", region_name=region)
        self._table = self._dynamodb.Table(table_name)

    def list_by_user(self, user_id: str) -> list[TrustedContact]:
        response = self._table.query(
            KeyConditionExpression=Key("user_id").eq(user_id),
            ConsistentRead=True,
        )
        items = [TrustedContact.model_validate(item) for item in response.get("Items", [])]
        items.sort(key=lambda item: item.created_at)
        return items

    def list_by_email(self, email: str) -> list[TrustedContact]:
        normalized = email.strip().lower()
        if not normalized:
            return []
        response = self._table.query(
            IndexName="ContactEmailIndex",
            KeyConditionExpression=Key("email").eq(normalized),
        )
        items = [TrustedContact.model_validate(item) for item in response.get("Items", [])]
        items.sort(key=lambda item: item.created_at)
        return items

    def get_by_id(self, user_id: str, contact_id: str) -> TrustedContact | None:
        response = self._table.get_item(
            Key={"user_id": user_id, "contact_id": contact_id},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return TrustedContact.model_validate(item) if item else None

    def create(self, contact: TrustedContact) -> TrustedContact:
        try:
            self._table.put_item(
                Item=contact.model_dump(exclude_none=True),
                ConditionExpression="attribute_not_exists(contact_id)",
            )
            return contact
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise ConflictError("Contact already exists.") from exc
            raise

    def increment_verification_attempts(
        self,
        user_id: str,
        contact_id: str,
        *,
        expected_attempts: int,
        updated_at: str,
    ) -> TrustedContact:
        try:
            response = self._table.update_item(
                Key={"user_id": user_id, "contact_id": contact_id},
                UpdateExpression=(
                    "SET verification_attempts = verification_attempts + :inc, "
                    "updated_at = :updated_at"
                ),
                ConditionExpression=(
                    "attribute_exists(contact_id) AND verification_status = :pending "
                    "AND verification_attempts = :expected"
                ),
                ExpressionAttributeValues={
                    ":inc": 1,
                    ":updated_at": updated_at,
                    ":pending": "PENDING",
                    ":expected": expected_attempts,
                },
                ReturnValues="ALL_NEW",
            )
            return TrustedContact.model_validate(response["Attributes"])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise ConflictError("Contact verification state changed. Please retry.") from exc
            raise

    def mark_verified(
        self,
        user_id: str,
        contact_id: str,
        *,
        verified_at: str,
        linked_user_id: str | None = None,
        notification_channels: list[NotificationChannel] | None = None,
    ) -> TrustedContact:
        set_clauses = [
            "verification_status = :verified",
            "verified_at = if_not_exists(verified_at, :verified_at)",
            "updated_at = :verified_at",
        ]
        expr_values: dict[str, Any] = {
            ":verified": "VERIFIED",
            ":verified_at": verified_at,
        }
        if linked_user_id is not None:
            set_clauses.append("linked_user_id = :linked_user_id")
            expr_values[":linked_user_id"] = linked_user_id
            # Invite acceptance may link an already-verified contact idempotently.
            condition = "attribute_exists(contact_id) AND verification_status <> :revoked"
            expr_values[":revoked"] = "REVOKED"
        else:
            condition = "attribute_exists(contact_id) AND verification_status = :pending"
            expr_values[":pending"] = "PENDING"
        if notification_channels is not None:
            set_clauses.append("notification_channels = :channels")
            expr_values[":channels"] = notification_channels

        try:
            response = self._table.update_item(
                Key={"user_id": user_id, "contact_id": contact_id},
                UpdateExpression=(
                    f"SET {', '.join(set_clauses)} "
                    "REMOVE verification_code_hash, verification_expires_at_epoch"
                ),
                ConditionExpression=condition,
                ExpressionAttributeValues=expr_values,
                ReturnValues="ALL_NEW",
            )
            return TrustedContact.model_validate(response["Attributes"])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise ConflictError("Contact is already verified, revoked, or not found.") from exc
            raise

    def mark_declined(
        self,
        user_id: str,
        contact_id: str,
        *,
        updated_at: str,
    ) -> TrustedContact:
        try:
            response = self._table.update_item(
                Key={"user_id": user_id, "contact_id": contact_id},
                UpdateExpression=(
                    "SET verification_status = :revoked, updated_at = :updated_at "
                    "REMOVE linked_user_id, verification_code_hash, verification_expires_at_epoch"
                ),
                ConditionExpression="attribute_exists(contact_id)",
                ExpressionAttributeValues={
                    ":revoked": "REVOKED",
                    ":updated_at": updated_at,
                },
                ReturnValues="ALL_NEW",
            )
            return TrustedContact.model_validate(response["Attributes"])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise NotFoundError("Trusted contact not found.") from exc
            raise

    def delete(self, user_id: str, contact_id: str) -> bool:
        try:
            self._table.delete_item(
                Key={"user_id": user_id, "contact_id": contact_id},
                ConditionExpression="attribute_exists(contact_id)",
            )
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise NotFoundError("Trusted contact not found.") from exc
            raise
