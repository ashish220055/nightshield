"""DynamoDB implementation of ContactRepository."""

from __future__ import annotations

from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from src.models.contact import TrustedContact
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
    ) -> TrustedContact:
        try:
            response = self._table.update_item(
                Key={"user_id": user_id, "contact_id": contact_id},
                UpdateExpression=(
                    "SET verification_status = :verified, "
                    "verified_at = :verified_at, "
                    "updated_at = :verified_at "
                    "REMOVE verification_code_hash, verification_expires_at_epoch"
                ),
                ConditionExpression=(
                    "attribute_exists(contact_id) AND verification_status = :pending"
                ),
                ExpressionAttributeValues={
                    ":verified": "VERIFIED",
                    ":verified_at": verified_at,
                    ":pending": "PENDING",
                },
                ReturnValues="ALL_NEW",
            )
            return TrustedContact.model_validate(response["Attributes"])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise ConflictError("Contact is already verified or not found.") from exc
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
