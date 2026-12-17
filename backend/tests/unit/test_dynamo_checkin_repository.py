"""Unit tests for DynamoCheckInRepository using stubbed boto3 table."""

from __future__ import annotations

from typing import Any

from src.repositories.dynamo_checkin_repository import DynamoCheckInRepository


class _FakeCheckInTable:
    def __init__(self, items: list[dict[str, Any]]) -> None:
        self._items = items

    def get_item(self, Key: dict[str, str], ConsistentRead: bool = False) -> dict[str, Any]:
        del ConsistentRead
        for item in self._items:
            if item["journey_id"] == Key["journey_id"] and item["checkin_id"] == Key["checkin_id"]:
                return {"Item": item}
        return {}

    def query(self, **kwargs: Any) -> dict[str, Any]:
        del kwargs
        return {"Items": self._items}


class _FakeResource:
    def __init__(self, table: _FakeCheckInTable) -> None:
        self._table = table

    def Table(self, name: str) -> _FakeCheckInTable:
        assert name == "nightshield-dev-checkins"
        return self._table


def test_dynamo_checkin_repository_reads_and_orders_by_sequence() -> None:
    items = [
        {
            "journey_id": "j-1",
            "checkin_id": "000002_b",
            "sequence": 2,
            "status": "PENDING",
            "due_at": "2026-12-17T18:30:00Z",
            "reminder_at": "2026-12-17T18:28:00Z",
            "source": "SYSTEM",
            "scheduler_name": "ns-dl-2",
            "journey_version": 2,
            "created_at": "2026-12-17T18:15:00Z",
        },
        {
            "journey_id": "j-1",
            "checkin_id": "000001_a",
            "sequence": 1,
            "status": "CONFIRMED",
            "due_at": "2026-12-17T18:15:00Z",
            "reminder_at": "2026-12-17T18:13:00Z",
            "confirmed_at": "2026-12-17T18:10:00Z",
            "source": "APP",
            "scheduler_name": "ns-dl-1",
            "journey_version": 1,
            "created_at": "2026-12-17T18:00:00Z",
        },
    ]
    repo = DynamoCheckInRepository(
        "nightshield-dev-checkins",
        client=_FakeResource(_FakeCheckInTable(items)),
    )

    fetched = repo.get_by_id("j-1", "000001_a")
    assert fetched is not None
    assert fetched.status == "CONFIRMED"

    ordered = repo.list_by_journey("j-1")
    assert [item.sequence for item in ordered] == [1, 2]
