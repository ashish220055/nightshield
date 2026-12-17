"""Unit tests for DynamoContactRepository using stubbed boto3 table."""

from __future__ import annotations

from typing import Any

import pytest
from botocore.exceptions import ClientError
from src.models.contact import TrustedContact
from src.repositories.dynamo_contact_repository import DynamoContactRepository
from src.shared.errors import ConflictError, NotFoundError


class _FakeContactsTable:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}

    def query(self, KeyConditionExpression: Any, ConsistentRead: bool = False) -> dict[str, Any]:
        del KeyConditionExpression, ConsistentRead
        return {"Items": list(self.items.values())}

    def get_item(self, Key: dict[str, str], ConsistentRead: bool = False) -> dict[str, Any]:
        del ConsistentRead
        item = self.items.get((Key["user_id"], Key["contact_id"]))
        return {"Item": item} if item else {}

    def put_item(self, Item: dict[str, Any], ConditionExpression: str) -> None:
        assert ConditionExpression == "attribute_not_exists(contact_id)"
        key = (str(Item["user_id"]), str(Item["contact_id"]))
        if key in self.items:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Exists"}},
                "PutItem",
            )
        self.items[key] = Item

    def update_item(self, **kwargs: Any) -> dict[str, Any]:
        key = (kwargs["Key"]["user_id"], kwargs["Key"]["contact_id"])
        item = self.items.get(key)
        if not item:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Missing"}},
                "UpdateItem",
            )
        values = kwargs["ExpressionAttributeValues"]
        if ":expected" in values:
            if item.get("verification_attempts", 0) != values[":expected"]:
                raise ClientError(
                    {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Mismatch"}},
                    "UpdateItem",
                )
            item["verification_attempts"] = int(item.get("verification_attempts", 0)) + 1
            item["updated_at"] = values[":updated_at"]
        else:
            if item.get("verification_status") != "PENDING":
                raise ClientError(
                    {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Verified"}},
                    "UpdateItem",
                )
            item["verification_status"] = values[":verified"]
            item["verified_at"] = values[":verified_at"]
            item["updated_at"] = values[":verified_at"]
            item.pop("verification_code_hash", None)
            item.pop("verification_expires_at_epoch", None)
        return {"Attributes": item}

    def delete_item(self, Key: dict[str, str], ConditionExpression: str) -> None:
        assert ConditionExpression == "attribute_exists(contact_id)"
        key = (Key["user_id"], Key["contact_id"])
        if key not in self.items:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Missing"}},
                "DeleteItem",
            )
        del self.items[key]


class _FakeDynamoResource:
    def __init__(self, table: _FakeContactsTable) -> None:
        self._table = table

    def Table(self, name: str) -> _FakeContactsTable:
        assert name == "nightshield-dev-trusted-contacts"
        return self._table


def test_dynamo_contact_repository_crud_and_conditional_transitions() -> None:
    table = _FakeContactsTable()
    repo = DynamoContactRepository(
        "nightshield-dev-trusted-contacts", client=_FakeDynamoResource(table)
    )

    contact = TrustedContact(
        user_id="u-1",
        contact_id="c-1",
        name="Rohan",
        email="rohan@example.com",
        notification_channels=["EMAIL"],
        verification_code_hash="hash-abc",
        verification_expires_at_epoch=2_000_000_000,
        created_at="2026-12-17T18:00:00Z",
        updated_at="2026-12-17T18:00:00Z",
    )

    repo.create(contact)
    assert len(repo.list_by_user("u-1")) == 1

    updated = repo.increment_verification_attempts(
        "u-1",
        "c-1",
        expected_attempts=0,
        updated_at="2026-12-17T18:01:00Z",
    )
    assert updated.verification_attempts == 1

    verified = repo.mark_verified("u-1", "c-1", verified_at="2026-12-17T18:02:00Z")
    assert verified.verification_status == "VERIFIED"
    assert verified.verification_code_hash is None

    with pytest.raises(ConflictError):
        repo.mark_verified("u-1", "c-1", verified_at="2026-12-17T18:03:00Z")

    assert repo.delete("u-1", "c-1") is True
    with pytest.raises(NotFoundError):
        repo.delete("u-1", "c-1")
