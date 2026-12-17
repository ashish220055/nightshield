"""DynamoDB implementation of CheckInRepository."""

from __future__ import annotations

from typing import Any

import boto3
from boto3.dynamodb.conditions import Key

from src.models.checkin import CheckIn


class DynamoCheckInRepository:
    """Read CheckIn items from the DynamoDB CheckIns table."""

    def __init__(self, table_name: str, *, client: Any | None = None, region: str = "ap-south-1"):
        self._table_name = table_name
        self._dynamodb = client or boto3.resource("dynamodb", region_name=region)
        self._table = self._dynamodb.Table(table_name)

    def get_by_id(self, journey_id: str, checkin_id: str) -> CheckIn | None:
        response = self._table.get_item(
            Key={"journey_id": journey_id, "checkin_id": checkin_id},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return CheckIn.model_validate(item) if item else None

    def list_by_journey(self, journey_id: str) -> list[CheckIn]:
        response = self._table.query(
            KeyConditionExpression=Key("journey_id").eq(journey_id),
            ScanIndexForward=True,
            ConsistentRead=True,
        )
        items = [CheckIn.model_validate(item) for item in response.get("Items", [])]
        items.sort(key=lambda item: item.sequence)
        return items
