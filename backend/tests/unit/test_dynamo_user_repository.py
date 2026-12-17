"""Unit tests for DynamoUserRepository and DynamoHealthCheck using stubbed boto3 clients."""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError
from src.models.user import UserProfile
from src.repositories.dynamo_user_repository import DynamoHealthCheck, DynamoUserRepository


class _FakeTable:
    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}
        self.raise_conditional_once = False

    def get_item(self, Key: dict[str, str], ConsistentRead: bool = False) -> dict[str, Any]:
        del ConsistentRead
        item = self.items.get(Key["user_id"])
        return {"Item": item} if item else {}

    def put_item(self, Item: dict[str, Any], ConditionExpression: str) -> None:
        assert ConditionExpression == "attribute_not_exists(user_id)"
        if self.raise_conditional_once:
            self.raise_conditional_once = False
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Exists"}},
                "PutItem",
            )
        self.items[str(Item["user_id"])] = Item


class _FakeDynamoResource:
    def __init__(self, table: _FakeTable) -> None:
        self._table = table

    def Table(self, name: str) -> _FakeTable:
        assert name == "nightshield-dev-users"
        return self._table


class _FakeDynamoClient:
    def __init__(self, status: str = "ACTIVE", fail: bool = False) -> None:
        self._status = status
        self._fail = fail

    def describe_table(self, TableName: str) -> dict[str, Any]:
        if self._fail:
            raise ClientError(
                {"Error": {"Code": "ResourceNotFoundException", "Message": "Missing"}},
                "DescribeTable",
            )
        return {"Table": {"TableName": TableName, "TableStatus": self._status}}


def test_dynamo_user_repository_creates_and_handles_conditional_race() -> None:
    table = _FakeTable()
    repo = DynamoUserRepository("nightshield-dev-users", client=_FakeDynamoResource(table))

    profile = UserProfile(
        user_id="sub-1",
        display_name="Riya",
        email="riya@example.com",
        created_at="2026-12-17T18:00:00Z",
        updated_at="2026-12-17T18:00:00Z",
    )

    created = repo.create_if_absent(profile)
    assert created.user_id == "sub-1"
    assert repo.get_by_id("sub-1") == profile

    table.raise_conditional_once = True
    raced = repo.create_if_absent(profile.model_copy(update={"display_name": "Different"}))
    assert raced.display_name == "Riya"


def test_dynamo_health_check_reports_active_and_degraded() -> None:
    ok_check = DynamoHealthCheck(
        "nightshield-dev-users",
        client=_FakeDynamoClient(status="ACTIVE"),
    ).health_check()
    assert ok_check.status == "ok"

    missing_check = DynamoHealthCheck(
        "nightshield-dev-users",
        client=_FakeDynamoClient(fail=True),
    ).health_check()
    assert missing_check.status == "degraded"
