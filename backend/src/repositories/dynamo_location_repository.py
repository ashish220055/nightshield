"""DynamoDB implementation of LocationRepository."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key

from src.models.location import LocationPoint
from src.shared.clock import Clock, SystemClock


class DynamoLocationRepository:
    """Persist and query JourneyLocations items in DynamoDB."""

    def __init__(
        self,
        table_name: str,
        *,
        client: Any | None = None,
        clock: Clock | None = None,
        region: str = "ap-south-1",
    ) -> None:
        self._table_name = table_name
        self._dynamodb = client or boto3.resource("dynamodb", region_name=region)
        self._table = self._dynamodb.Table(table_name)
        self._clock = clock or SystemClock()

    def add_point(self, point: LocationPoint) -> LocationPoint:
        item = point.model_dump()
        # DynamoDB rejects native Python floats; store numeric fields as Decimal.
        item["latitude"] = Decimal(str(point.latitude))
        item["longitude"] = Decimal(str(point.longitude))
        item["accuracy_meters"] = Decimal(str(point.accuracy_meters))
        self._table.put_item(Item=item)
        return point

    def get_latest(self, journey_id: str) -> LocationPoint | None:
        response = self._table.query(
            KeyConditionExpression=Key("journey_id").eq(journey_id),
            ScanIndexForward=False,
            Limit=1,
            ConsistentRead=True,
        )
        items = response.get("Items", [])
        if not items:
            return None
        point = LocationPoint.model_validate(items[0])
        if int(self._clock.utc_now().timestamp()) >= point.expires_at_epoch:
            return None
        return point
