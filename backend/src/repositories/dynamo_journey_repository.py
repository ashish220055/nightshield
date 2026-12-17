"""DynamoDB implementation of JourneyRepository using conditional transactions."""

from __future__ import annotations

import base64
import json
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from src.models.checkin import CheckIn
from src.models.journey import Journey, JourneyEvent
from src.shared.errors import ConflictError

_SERIALIZER = TypeSerializer()


def _serialize_item(item: dict[str, Any]) -> dict[str, Any]:
    return {key: _SERIALIZER.serialize(value) for key, value in item.items()}


def _encode_cursor(last_key: dict[str, Any]) -> str:
    raw = json.dumps(last_key).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(token: str) -> dict[str, Any] | None:
    try:
        padding = "=" * (-len(token) % 4)
        decoded = base64.urlsafe_b64decode(f"{token}{padding}").decode("utf-8")
        parsed = json.loads(decoded)
        return parsed if isinstance(parsed, dict) else None
    except (ValueError, json.JSONDecodeError):
        return None


class DynamoJourneyRepository:
    """Persist Journeys, JourneyEvents, and atomic Users.active_journey_id guards."""

    def __init__(
        self,
        *,
        journeys_table_name: str,
        journey_events_table_name: str,
        users_table_name: str,
        checkins_table_name: str = "nightshield-local-checkins",
        dynamodb_resource: Any | None = None,
        dynamodb_client: Any | None = None,
        region: str = "ap-south-1",
    ) -> None:
        self._journeys_table_name = journeys_table_name
        self._events_table_name = journey_events_table_name
        self._users_table_name = users_table_name
        self._checkins_table_name = checkins_table_name
        self._resource = dynamodb_resource or boto3.resource("dynamodb", region_name=region)
        self._client = dynamodb_client or boto3.client("dynamodb", region_name=region)
        self._journeys_table = self._resource.Table(journeys_table_name)
        self._events_table = self._resource.Table(journey_events_table_name)

    def get_by_id(self, journey_id: str) -> Journey | None:
        response = self._journeys_table.get_item(
            Key={"journey_id": journey_id},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return Journey.model_validate(item) if item else None

    def list_by_user(
        self,
        user_id: str,
        *,
        limit: int = 20,
        next_token: str | None = None,
    ) -> tuple[list[Journey], str | None]:
        query_kwargs: dict[str, Any] = {
            "IndexName": "UserJourneysIndex",
            "KeyConditionExpression": Key("user_id").eq(user_id),
            "ScanIndexForward": False,
            "Limit": limit,
        }
        if next_token:
            start_key = _decode_cursor(next_token)
            if start_key is not None:
                query_kwargs["ExclusiveStartKey"] = start_key

        response = self._journeys_table.query(**query_kwargs)
        items = [Journey.model_validate(item) for item in response.get("Items", [])]
        last_evaluated = response.get("LastEvaluatedKey")
        cursor = _encode_cursor(last_evaluated) if isinstance(last_evaluated, dict) else None
        return items, cursor

    def create_journey(
        self,
        journey: Journey,
        *,
        event: JourneyEvent,
        acquire_active_guard: bool,
        checkin: CheckIn | None = None,
    ) -> Journey:
        transact_items: list[dict[str, Any]] = [
            {
                "Put": {
                    "TableName": self._journeys_table_name,
                    "Item": _serialize_item(journey.model_dump(exclude_none=True)),
                    "ConditionExpression": "attribute_not_exists(journey_id)",
                }
            }
        ]
        user_guard_index: int | None = None
        if acquire_active_guard:
            user_guard_index = len(transact_items)
            transact_items.append(
                {
                    "Update": {
                        "TableName": self._users_table_name,
                        "Key": _serialize_item({"user_id": journey.user_id}),
                        "UpdateExpression": "SET active_journey_id = :jid, updated_at = :now",
                        "ConditionExpression": (
                            "attribute_exists(user_id) AND "
                            "(attribute_not_exists(active_journey_id) "
                            "OR active_journey_id = :null_val)"
                        ),
                        "ExpressionAttributeValues": _serialize_item(
                            {
                                ":jid": journey.journey_id,
                                ":now": journey.updated_at,
                                ":null_val": None,
                            }
                        ),
                    }
                }
            )
        if checkin is not None:
            transact_items.append(
                {
                    "Put": {
                        "TableName": self._checkins_table_name,
                        "Item": _serialize_item(checkin.model_dump(exclude_none=True)),
                        "ConditionExpression": "attribute_not_exists(checkin_id)",
                    }
                }
            )
        transact_items.append(
            {
                "Put": {
                    "TableName": self._events_table_name,
                    "Item": _serialize_item(event.model_dump(exclude_none=True)),
                    "ConditionExpression": "attribute_not_exists(occurred_at_event_id)",
                }
            }
        )

        self._execute_transaction(transact_items, user_guard_index=user_guard_index)
        return journey

    def transition_journey(
        self,
        *,
        journey_id: str,
        expected_version: int,
        expected_status: str,
        updated_journey: Journey,
        event: JourneyEvent,
        acquire_active_guard: bool = False,
        release_active_guard: bool = False,
        expected_checkin_id: str | None = None,
        expected_checkin_status: str | None = None,
        updated_checkin: CheckIn | None = None,
        new_checkin: CheckIn | None = None,
    ) -> Journey:
        transact_items: list[dict[str, Any]] = [
            {
                "Put": {
                    "TableName": self._journeys_table_name,
                    "Item": _serialize_item(updated_journey.model_dump(exclude_none=True)),
                    "ConditionExpression": (
                        "attribute_exists(journey_id) AND version = :expected_version "
                        "AND #st = :expected_status"
                    ),
                    "ExpressionAttributeNames": {"#st": "status"},
                    "ExpressionAttributeValues": _serialize_item(
                        {
                            ":expected_version": expected_version,
                            ":expected_status": expected_status,
                        }
                    ),
                }
            }
        ]
        user_guard_index: int | None = None
        if acquire_active_guard:
            user_guard_index = len(transact_items)
            transact_items.append(
                {
                    "Update": {
                        "TableName": self._users_table_name,
                        "Key": _serialize_item({"user_id": updated_journey.user_id}),
                        "UpdateExpression": "SET active_journey_id = :jid, updated_at = :now",
                        "ConditionExpression": (
                            "attribute_exists(user_id) AND "
                            "(attribute_not_exists(active_journey_id) "
                            "OR active_journey_id = :null_val)"
                        ),
                        "ExpressionAttributeValues": _serialize_item(
                            {
                                ":jid": journey_id,
                                ":now": updated_journey.updated_at,
                                ":null_val": None,
                            }
                        ),
                    }
                }
            )
        elif release_active_guard:
            transact_items.append(
                {
                    "Update": {
                        "TableName": self._users_table_name,
                        "Key": _serialize_item({"user_id": updated_journey.user_id}),
                        "UpdateExpression": "REMOVE active_journey_id SET updated_at = :now",
                        "ConditionExpression": "active_journey_id = :jid",
                        "ExpressionAttributeValues": _serialize_item(
                            {
                                ":jid": journey_id,
                                ":now": updated_journey.updated_at,
                            }
                        ),
                    }
                }
            )

        if updated_checkin is not None and expected_checkin_id and expected_checkin_status:
            transact_items.append(
                {
                    "Put": {
                        "TableName": self._checkins_table_name,
                        "Item": _serialize_item(updated_checkin.model_dump(exclude_none=True)),
                        "ConditionExpression": (
                            "attribute_exists(checkin_id) AND #cst = :expected_checkin_status"
                        ),
                        "ExpressionAttributeNames": {"#cst": "status"},
                        "ExpressionAttributeValues": _serialize_item(
                            {":expected_checkin_status": expected_checkin_status}
                        ),
                    }
                }
            )

        if new_checkin is not None:
            transact_items.append(
                {
                    "Put": {
                        "TableName": self._checkins_table_name,
                        "Item": _serialize_item(new_checkin.model_dump(exclude_none=True)),
                        "ConditionExpression": "attribute_not_exists(checkin_id)",
                    }
                }
            )

        transact_items.append(
            {
                "Put": {
                    "TableName": self._events_table_name,
                    "Item": _serialize_item(event.model_dump(exclude_none=True)),
                    "ConditionExpression": "attribute_not_exists(occurred_at_event_id)",
                }
            }
        )
        self._execute_transaction(transact_items, user_guard_index=user_guard_index)
        return updated_journey

    def list_events(self, journey_id: str) -> list[JourneyEvent]:
        response = self._events_table.query(
            KeyConditionExpression=Key("journey_id").eq(journey_id),
            ScanIndexForward=True,
            ConsistentRead=True,
        )
        return [JourneyEvent.model_validate(item) for item in response.get("Items", [])]

    def append_event(self, event: JourneyEvent) -> None:
        try:
            self._events_table.put_item(
                Item=event.model_dump(exclude_none=True),
                ConditionExpression="attribute_not_exists(occurred_at_event_id)",
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return
            raise

    def _execute_transaction(
        self,
        transact_items: list[dict[str, Any]],
        *,
        user_guard_index: int | None,
    ) -> None:
        try:
            self._client.transact_write_items(TransactItems=transact_items)
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code")
            if error_code == "TransactionCanceledException":
                reasons = exc.response.get("CancellationReasons", [])
                if (
                    user_guard_index is not None
                    and user_guard_index < len(reasons)
                    and reasons[user_guard_index].get("Code") == "ConditionalCheckFailed"
                ):
                    raise ConflictError(
                        "An active journey is already in progress.",
                        code="ACTIVE_JOURNEY_EXISTS",
                    ) from exc
                raise ConflictError(
                    "Journey state changed concurrently. Please retry.",
                    code="CONCURRENT_MODIFICATION",
                ) from exc
            raise
