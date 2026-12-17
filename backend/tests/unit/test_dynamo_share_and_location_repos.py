"""Unit tests for DynamoLocationRepository and DynamoShareRepository with stubbed boto3."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from botocore.exceptions import ClientError
from src.models.location import LocationPoint
from src.models.share import ShareLink, SharePermissions
from src.repositories.dynamo_location_repository import DynamoLocationRepository
from src.repositories.dynamo_share_repository import DynamoShareRepository
from src.shared.clock import FrozenClock
from src.shared.errors import ConflictError, NotFoundError


class _FakeTable:
    def __init__(self) -> None:
        self.put_calls: list[dict[str, Any]] = []
        self.query_calls: list[dict[str, Any]] = []
        self.update_calls: list[dict[str, Any]] = []
        self.get_item_response: dict[str, Any] = {}
        self.query_response: dict[str, Any] = {"Items": []}
        self.update_response: dict[str, Any] = {}
        self.put_error: ClientError | None = None
        self.update_error: ClientError | None = None

    def put_item(self, **kwargs: Any) -> dict[str, Any]:
        if self.put_error is not None:
            raise self.put_error
        self.put_calls.append(kwargs)
        return {}

    def get_item(self, **kwargs: Any) -> dict[str, Any]:
        del kwargs
        return self.get_item_response

    def query(self, **kwargs: Any) -> dict[str, Any]:
        self.query_calls.append(kwargs)
        return self.query_response

    def update_item(self, **kwargs: Any) -> dict[str, Any]:
        if self.update_error is not None:
            raise self.update_error
        self.update_calls.append(kwargs)
        return self.update_response


class _FakeDynamoResource:
    def __init__(self, table: _FakeTable) -> None:
        self._table = table

    def Table(self, name: str) -> _FakeTable:
        del name
        return self._table


def test_dynamo_location_repository_serializes_decimals_and_checks_ttl() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    table = _FakeTable()
    repo = DynamoLocationRepository(
        "JourneyLocations",
        client=_FakeDynamoResource(table),
        clock=clock,
    )

    point = LocationPoint(
        journey_id="j-1",
        recorded_at_seq="2026-12-17T18:00:00Z#uuid-1",
        latitude=12.9716,
        longitude=77.5946,
        accuracy_meters=14.2,
        recorded_at="2026-12-17T18:00:00Z",
        received_at="2026-12-17T18:00:00Z",
        expires_at_epoch=int(clock.utc_now().timestamp()) + 60,
    )
    repo.add_point(point)
    stored_item = table.put_calls[0]["Item"]
    assert isinstance(stored_item["latitude"], Decimal)
    assert isinstance(stored_item["longitude"], Decimal)
    assert isinstance(stored_item["accuracy_meters"], Decimal)

    table.query_response = {"Items": [stored_item]}
    loaded = repo.get_latest("j-1")
    assert loaded is not None
    assert loaded.latitude == pytest.approx(12.9716)

    clock.advance(60)
    assert repo.get_latest("j-1") is None


def test_dynamo_share_repository_handles_conditions_and_revocation() -> None:
    table = _FakeTable()
    repo = DynamoShareRepository("ShareLinks", client=_FakeDynamoResource(table))

    share = ShareLink(
        token_hash="a" * 64,
        share_id="share-1",
        journey_id="j-1",
        owner_user_id="user-1",
        permissions=SharePermissions(include_location=True, include_destination=True),
        expires_at="2026-12-17T19:00:00Z",
        expires_at_epoch=1797534000,
        revoked=False,
        created_at="2026-12-17T18:00:00Z",
    )
    repo.create(share)
    assert table.put_calls[0]["ConditionExpression"] == "attribute_not_exists(token_hash)"

    table.put_error = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "dup"}},
        "PutItem",
    )
    with pytest.raises(ConflictError):
        repo.create(share)

    revoked_item = share.model_dump()
    revoked_item["revoked"] = True
    table.update_response = {"Attributes": revoked_item}
    revoked = repo.revoke(share.token_hash, owner_user_id="user-1")
    assert revoked.revoked is True

    table.update_error = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "bad owner"}},
        "UpdateItem",
    )
    with pytest.raises(NotFoundError):
        repo.revoke(share.token_hash, owner_user_id="other-user")
