"""Unit tests for EventBridgeSchedulerAdapter using a stubbed boto3 client."""

from __future__ import annotations

import json
from typing import Any

from botocore.exceptions import ClientError
from src.integrations.eventbridge_scheduler import (
    EventBridgeSchedulerAdapter,
    to_scheduler_expression,
)
from src.integrations.interfaces import ScheduledEventRequest


class _FakeSchedulerClient:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []
        self.deleted: list[dict[str, str]] = []
        self.missing_on_delete = False

    def create_schedule(self, **kwargs: Any) -> dict[str, Any]:
        self.created.append(kwargs)
        return {
            "ScheduleArn": f"arn:aws:scheduler:ap-south-1:000000000000:schedule/{kwargs['Name']}"
        }

    def delete_schedule(self, **kwargs: Any) -> None:
        if self.missing_on_delete:
            raise ClientError(
                {"Error": {"Code": "ResourceNotFoundException", "Message": "Already deleted"}},
                "DeleteSchedule",
            )
        self.deleted.append(kwargs)

    def get_schedule_group(self, Name: str) -> dict[str, Any]:
        return {"Name": Name, "State": "ACTIVE"}


def test_eventbridge_scheduler_creates_and_deletes_one_time_schedules() -> None:
    client = _FakeSchedulerClient()
    adapter = EventBridgeSchedulerAdapter(
        schedule_group_name="nightshield-dev-schedules",
        role_arn="arn:aws:iam::000000000000:role/sched-role",
        reminder_lambda_arn="arn:aws:lambda:ap-south-1:000000000000:function:rem",
        deadline_lambda_arn="arn:aws:lambda:ap-south-1:000000000000:function:dl",
        client=client,
    )

    assert to_scheduler_expression("2026-12-17T18:15:00Z") == "at(2026-12-17T18:15:00)"

    arn = adapter.schedule_once(
        ScheduledEventRequest(
            schedule_name="ns-dev-j1-s1-dl",
            scheduled_for_iso="2026-12-17T18:15:00Z",
            event_id="dl-1",
            journey_id="j-1",
            checkin_id="c-1",
            expected_journey_version=1,
            event_type="CHECKIN_DEADLINE",
        )
    )
    assert "ns-dev-j1-s1-dl" in arn
    assert client.created[0]["ActionAfterCompletion"] == "DELETE"
    assert client.created[0]["ScheduleExpression"] == "at(2026-12-17T18:15:00)"
    assert client.created[0]["Target"]["Arn"].endswith(":function:dl")
    assert json.loads(client.created[0]["Target"]["Input"])["expected_journey_version"] == 1

    adapter.delete_schedule("ns-dev-j1-s1-dl")
    assert len(client.deleted) == 1

    client.missing_on_delete = True
    adapter.delete_schedule("ns-dev-j1-s1-dl")
    assert adapter.health_check().status == "ok"
