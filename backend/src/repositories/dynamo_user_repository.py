"""DynamoDB implementation of UserRepository and readiness health probe."""

from __future__ import annotations

from typing import Any

import boto3
from botocore.exceptions import ClientError

from src.models.health import DependencyCheck
from src.models.user import UserProfile


class DynamoUserRepository:
    """Persist and retrieve UserProfile records in the DynamoDB Users table."""

    def __init__(self, table_name: str, *, client: Any | None = None, region: str = "ap-south-1"):
        self._table_name = table_name
        self._dynamodb = client or boto3.resource("dynamodb", region_name=region)
        self._table = self._dynamodb.Table(table_name)

    def get_by_id(self, user_id: str) -> UserProfile | None:
        response = self._table.get_item(Key={"user_id": user_id}, ConsistentRead=True)
        item = response.get("Item")
        if not item:
            return None
        return UserProfile.model_validate(item)

    def create_if_absent(self, profile: UserProfile) -> UserProfile:
        item = profile.model_dump(exclude_none=True)
        try:
            self._table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(user_id)",
            )
            return profile
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code")
            if error_code == "ConditionalCheckFailedException":
                existing = self.get_by_id(profile.user_id)
                if existing is not None:
                    return existing
            raise


class DynamoHealthCheck:
    """Readiness probe verifying the Users DynamoDB table is reachable and active."""

    def __init__(self, table_name: str, *, client: Any | None = None, region: str = "ap-south-1"):
        self._table_name = table_name
        self._client = client or boto3.client("dynamodb", region_name=region)

    def health_check(self) -> DependencyCheck:
        try:
            response = self._client.describe_table(TableName=self._table_name)
            status = response.get("Table", {}).get("TableStatus", "UNKNOWN")
            if status == "ACTIVE":
                return DependencyCheck(
                    name="dynamodb_users",
                    status="ok",
                    detail=f"Table {self._table_name} is ACTIVE.",
                )
            return DependencyCheck(
                name="dynamodb_users",
                status="degraded",
                detail=f"Table {self._table_name} status is {status}.",
            )
        except ClientError:
            return DependencyCheck(
                name="dynamodb_users",
                status="degraded",
                detail=f"Unable to describe table {self._table_name}.",
            )
