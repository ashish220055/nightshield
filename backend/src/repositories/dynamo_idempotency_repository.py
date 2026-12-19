"""DynamoDB implementation of IdempotencyRepository."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError

from src.models.idempotency import IdempotencyRecord
from src.shared.clock import Clock, SystemClock


def _from_dynamo_value(value: Any) -> Any:
    """Recursively normalize DynamoDB Decimal values into JSON-native ints/floats."""
    if isinstance(value, Decimal):
        return int(value) if value == int(value) else float(value)
    if isinstance(value, list):
        return [_from_dynamo_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _from_dynamo_value(val) for key, val in value.items()}
    return value


class DynamoIdempotencyRepository:
    """Persist and replay API idempotency records in DynamoDB."""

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

    def get_by_key(self, scoped_key: str) -> IdempotencyRecord | None:
        response = self._table.get_item(
            Key={"idempotency_key": scoped_key},
            ConsistentRead=True,
        )
        item = response.get("Item")
        if not item:
            return None
        record = IdempotencyRecord.model_validate(_from_dynamo_value(item))
        # Explicit expiry check because DynamoDB TTL deletion is asynchronous.
        if int(self._clock.utc_now().timestamp()) >= record.expires_at_epoch:
            return None
        return record

    def save_if_absent(self, record: IdempotencyRecord) -> IdempotencyRecord | None:
        try:
            self._table.put_item(
                Item=record.model_dump(exclude_none=True),
                ConditionExpression="attribute_not_exists(idempotency_key)",
            )
            return None
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return self.get_by_key(record.idempotency_key)
            raise
