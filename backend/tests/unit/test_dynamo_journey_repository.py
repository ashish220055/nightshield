"""Unit tests for DynamoJourneyRepository transactions and active guard mapping."""

from __future__ import annotations

from typing import Any

import pytest
from botocore.exceptions import ClientError
from src.models.journey import Journey, JourneyEvent
from src.repositories.dynamo_journey_repository import DynamoJourneyRepository
from src.shared.errors import ConflictError


class _FakeDynamoClient:
    def __init__(self, *, cancel_reason_at_1: str | None = None) -> None:
        self.transactions: list[list[dict[str, Any]]] = []
        self.cancel_reason_at_1 = cancel_reason_at_1

    def transact_write_items(self, TransactItems: list[dict[str, Any]]) -> None:
        if self.cancel_reason_at_1:
            raise ClientError(
                {
                    "Error": {"Code": "TransactionCanceledException", "Message": "Cancelled"},
                    "CancellationReasons": [
                        {"Code": "None"},
                        {"Code": self.cancel_reason_at_1},
                        {"Code": "None"},
                    ],
                },
                "TransactWriteItems",
            )
        self.transactions.append(TransactItems)


class _FakeTable:
    def __init__(self, items: list[dict[str, Any]] | None = None) -> None:
        self._items = items or []

    def get_item(self, Key: dict[str, str], ConsistentRead: bool = False) -> dict[str, Any]:
        del ConsistentRead
        for item in self._items:
            if item["journey_id"] == Key["journey_id"]:
                return {"Item": item}
        return {}

    def query(self, **kwargs: Any) -> dict[str, Any]:
        del kwargs
        return {"Items": self._items}


class _FakeResource:
    def __init__(self, journeys_table: _FakeTable, events_table: _FakeTable) -> None:
        self._journeys = journeys_table
        self._events = events_table

    def Table(self, name: str) -> _FakeTable:
        if "events" in name:
            return self._events
        return self._journeys


def test_dynamo_journey_repository_create_and_guard_conflict() -> None:
    client = _FakeDynamoClient()
    repo = DynamoJourneyRepository(
        journeys_table_name="nightshield-dev-journeys",
        journey_events_table_name="nightshield-dev-journey-events",
        users_table_name="nightshield-dev-users",
        dynamodb_resource=_FakeResource(_FakeTable(), _FakeTable()),
        dynamodb_client=client,
    )

    journey = Journey(
        journey_id="jrn-1",
        user_id="user-1",
        status="ACTIVE",
        destination_label="Home",
        started_at="2026-12-17T18:00:00Z",
        expected_arrival_at="2026-12-17T19:00:00Z",
        checkin_interval_seconds=900,
        grace_period_seconds=180,
        next_checkin_due_at="2026-12-17T18:15:00Z",
        contact_ids=["cnt-1"],
        created_at="2026-12-17T18:00:00Z",
        updated_at="2026-12-17T18:00:00Z",
    )
    event = JourneyEvent(
        journey_id="jrn-1",
        occurred_at_event_id="2026-12-17T18:00:00Z#evt-1",
        event_id="evt-1",
        event_type="JOURNEY_STARTED",
        actor_type="TRAVELLER",
        summary="Journey started.",
        metadata={"version": 1},
        occurred_at="2026-12-17T18:00:00Z",
    )

    repo.create_journey(journey, event=event, acquire_active_guard=True)
    assert len(client.transactions) == 1
    assert len(client.transactions[0]) == 3

    conflict_client = _FakeDynamoClient(cancel_reason_at_1="ConditionalCheckFailed")
    conflict_repo = DynamoJourneyRepository(
        journeys_table_name="nightshield-dev-journeys",
        journey_events_table_name="nightshield-dev-journey-events",
        users_table_name="nightshield-dev-users",
        dynamodb_resource=_FakeResource(_FakeTable(), _FakeTable()),
        dynamodb_client=conflict_client,
    )
    with pytest.raises(ConflictError) as exc_info:
        conflict_repo.create_journey(journey, event=event, acquire_active_guard=True)
    assert exc_info.value.code == "ACTIVE_JOURNEY_EXISTS"
