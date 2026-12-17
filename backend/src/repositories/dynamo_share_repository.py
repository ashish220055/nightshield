"""DynamoDB implementation of ShareRepository."""

from __future__ import annotations

from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from src.models.share import ShareLink
from src.shared.errors import ConflictError, NotFoundError


class DynamoShareRepository:
    """Persist, query, and revoke hashed ShareLink items in DynamoDB."""

    def __init__(self, table_name: str, *, client: Any | None = None, region: str = "ap-south-1"):
        self._table_name = table_name
        self._dynamodb = client or boto3.resource("dynamodb", region_name=region)
        self._table = self._dynamodb.Table(table_name)

    def create(self, share: ShareLink) -> ShareLink:
        try:
            self._table.put_item(
                Item=share.model_dump(exclude_none=True),
                ConditionExpression="attribute_not_exists(token_hash)",
            )
            return share
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise ConflictError("Share token collision detected.") from exc
            raise

    def get_by_token_hash(self, token_hash: str) -> ShareLink | None:
        response = self._table.get_item(Key={"token_hash": token_hash}, ConsistentRead=True)
        item = response.get("Item")
        return ShareLink.model_validate(item) if item else None

    def list_by_journey(self, journey_id: str) -> list[ShareLink]:
        response = self._table.query(
            IndexName="JourneySharesIndex",
            KeyConditionExpression=Key("journey_id").eq(journey_id),
            ScanIndexForward=False,
        )
        return [ShareLink.model_validate(item) for item in response.get("Items", [])]

    def revoke(self, token_hash: str, *, owner_user_id: str) -> ShareLink:
        try:
            response = self._table.update_item(
                Key={"token_hash": token_hash},
                UpdateExpression="SET revoked = :revoked",
                ConditionExpression="attribute_exists(token_hash) AND owner_user_id = :owner",
                ExpressionAttributeValues={
                    ":revoked": True,
                    ":owner": owner_user_id,
                },
                ReturnValues="ALL_NEW",
            )
            return ShareLink.model_validate(response["Attributes"])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise NotFoundError("Share link not found.") from exc
            raise

    def touch_last_accessed(self, token_hash: str, *, accessed_at: str) -> None:
        try:
            self._table.update_item(
                Key={"token_hash": token_hash},
                UpdateExpression="SET last_accessed_at = :accessed_at",
                ConditionExpression="attribute_exists(token_hash)",
                ExpressionAttributeValues={":accessed_at": accessed_at},
            )
        except ClientError:
            return
