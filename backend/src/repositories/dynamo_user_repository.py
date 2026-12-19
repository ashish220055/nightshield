"""DynamoDB implementation of UserRepository and readiness health probe."""

from __future__ import annotations

from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from src.models.health import DependencyCheck
from src.models.user import UserPreferences, UserProfile
from src.shared.errors import NotFoundError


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

    def get_by_email(self, email: str) -> UserProfile | None:
        normalized = email.strip().lower()
        if not normalized:
            return None
        response = self._table.query(
            IndexName="EmailIndex",
            KeyConditionExpression=Key("email").eq(normalized),
            Limit=1,
        )
        items = response.get("Items", [])
        if not items:
            return None
        return UserProfile.model_validate(items[0])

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

    def update_profile(
        self,
        user_id: str,
        *,
        display_name: str | None = None,
        phone_e164: str | None = None,
        clear_phone: bool = False,
        timezone: str | None = None,
        preferences: UserPreferences | None = None,
        updated_at: str,
    ) -> UserProfile:
        set_clauses: list[str] = ["updated_at = :updated_at"]
        remove_clauses: list[str] = []
        expr_names: dict[str, str] = {}
        expr_values: dict[str, Any] = {":updated_at": updated_at}

        if display_name is not None:
            set_clauses.append("display_name = :display_name")
            expr_values[":display_name"] = display_name
        if clear_phone:
            remove_clauses.append("phone_e164")
        elif phone_e164 is not None:
            set_clauses.append("phone_e164 = :phone_e164")
            expr_values[":phone_e164"] = phone_e164
        if timezone is not None:
            expr_names["#tz"] = "timezone"
            set_clauses.append("#tz = :timezone")
            expr_values[":timezone"] = timezone
        if preferences is not None:
            set_clauses.append("preferences = :preferences")
            expr_values[":preferences"] = preferences.model_dump()

        expression = f"SET {', '.join(set_clauses)}"
        if remove_clauses:
            expression = f"{expression} REMOVE {', '.join(remove_clauses)}"

        kwargs: dict[str, Any] = {
            "Key": {"user_id": user_id},
            "UpdateExpression": expression,
            "ExpressionAttributeValues": expr_values,
            "ConditionExpression": "attribute_exists(user_id)",
            "ReturnValues": "ALL_NEW",
        }
        if expr_names:
            kwargs["ExpressionAttributeNames"] = expr_names

        try:
            response = self._table.update_item(**kwargs)
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code")
            if error_code == "ConditionalCheckFailedException":
                raise NotFoundError("User profile not found.") from exc
            raise
        return UserProfile.model_validate(response["Attributes"])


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
