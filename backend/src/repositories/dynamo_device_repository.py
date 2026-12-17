"""DynamoDB implementation of DeviceTokenRepository."""

from __future__ import annotations

from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from src.models.device import DeviceTokenRecord


class DynamoDeviceTokenRepository:
    """Persist and manage multi-device Android push tokens in DynamoDB."""

    def __init__(self, table_name: str, *, client: Any | None = None, region: str = "ap-south-1"):
        self._table_name = table_name
        self._dynamodb = client or boto3.resource("dynamodb", region_name=region)
        self._table = self._dynamodb.Table(table_name)

    def upsert_device(self, record: DeviceTokenRecord) -> DeviceTokenRecord:
        self._table.put_item(Item=record.model_dump(exclude_none=True))
        return record

    def get_device(self, user_id: str, device_id: str) -> DeviceTokenRecord | None:
        response = self._table.get_item(
            Key={"user_id": user_id, "device_id": device_id},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return DeviceTokenRecord.model_validate(item) if item else None

    def list_by_user(self, user_id: str) -> list[DeviceTokenRecord]:
        response = self._table.query(
            KeyConditionExpression=Key("user_id").eq(user_id),
            ConsistentRead=True,
        )
        return [DeviceTokenRecord.model_validate(item) for item in response.get("Items", [])]

    def disable_device(self, user_id: str, device_id: str, *, updated_at: str) -> None:
        try:
            self._table.update_item(
                Key={"user_id": user_id, "device_id": device_id},
                UpdateExpression="SET enabled = :disabled, updated_at = :now",
                ConditionExpression="attribute_exists(user_id) AND attribute_exists(device_id)",
                ExpressionAttributeValues={":disabled": False, ":now": updated_at},
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return
            raise

    def delete_device(self, user_id: str, device_id: str) -> bool:
        try:
            response = self._table.delete_item(
                Key={"user_id": user_id, "device_id": device_id},
                ReturnValues="ALL_OLD",
            )
            return bool(response.get("Attributes"))
        except ClientError:
            raise
