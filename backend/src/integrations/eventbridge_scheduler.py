"""EventBridge Scheduler adapter for one-time reminder and deadline timers."""

from __future__ import annotations

import json
from typing import Any

import boto3
from botocore.exceptions import ClientError

from src.integrations.interfaces import ScheduledEventRequest
from src.models.health import DependencyCheck


def to_scheduler_expression(utc_iso: str) -> str:
    """Format a UTC ISO-8601 timestamp into EventBridge Scheduler at(...) expression."""
    normalized = utc_iso.removesuffix("Z")
    if len(normalized) > 19:
        normalized = normalized[:19]
    return f"at({normalized})"


class EventBridgeSchedulerAdapter:
    """Create and delete one-time EventBridge Scheduler schedules."""

    def __init__(
        self,
        *,
        schedule_group_name: str,
        role_arn: str,
        reminder_lambda_arn: str = "",
        deadline_lambda_arn: str = "",
        escalation_lambda_arn: str = "",
        client: Any | None = None,
        region: str = "ap-south-1",
    ) -> None:
        self._group_name = schedule_group_name
        self._role_arn = role_arn
        self._reminder_arn = reminder_lambda_arn
        self._deadline_arn = deadline_lambda_arn
        self._escalation_arn = escalation_lambda_arn
        self._client = client or boto3.client("scheduler", region_name=region)

    def schedule_once(self, request: ScheduledEventRequest) -> str:
        if request.event_type == "CHECKIN_REMINDER":
            target_arn = self._reminder_arn
        elif request.event_type == "ESCALATION_STEP":
            target_arn = self._escalation_arn
        else:
            target_arn = self._deadline_arn
        payload = {
            "event_id": request.event_id,
            "journey_id": request.journey_id,
            "checkin_id": request.checkin_id,
            "expected_journey_version": request.expected_journey_version,
            "event_type": request.event_type,
            "scheduled_for": request.scheduled_for_iso,
        }
        response = self._client.create_schedule(
            Name=request.schedule_name,
            GroupName=self._group_name,
            ScheduleExpression=to_scheduler_expression(request.scheduled_for_iso),
            ScheduleExpressionTimezone="UTC",
            FlexibleTimeWindow={"Mode": "OFF"},
            ActionAfterCompletion="DELETE",
            Target={
                "Arn": target_arn,
                "RoleArn": self._role_arn,
                "Input": json.dumps(payload),
            },
        )
        return str(response.get("ScheduleArn", request.schedule_name))

    def delete_schedule(self, schedule_name: str) -> None:
        try:
            self._client.delete_schedule(Name=schedule_name, GroupName=self._group_name)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ResourceNotFoundException":
                return
            raise

    def health_check(self) -> DependencyCheck:
        try:
            self._client.get_schedule_group(Name=self._group_name)
            return DependencyCheck(
                name="scheduler",
                status="ok",
                detail=f"EventBridge schedule group {self._group_name} ready.",
            )
        except ClientError:
            return DependencyCheck(
                name="scheduler",
                status="degraded",
                detail=f"Unable to reach schedule group {self._group_name}.",
            )
