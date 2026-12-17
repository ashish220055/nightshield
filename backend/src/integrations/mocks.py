"""Local mock adapters for AWS-dependent services and notification providers."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from src.integrations.interfaces import (
    NotificationDispatchRequest,
    NotificationDispatchResult,
    ScheduledEventRequest,
)
from src.models.health import DependencyCheck


@dataclass(frozen=True)
class RecordedVerificationChallenge:
    """In-memory verification challenge recorded during tests/local demos."""

    challenge_id: str
    contact_id: str
    channel: str
    destination_masked: str
    code: str


def _mask_destination(value: str) -> str:
    """Mask phone numbers or email addresses so raw destinations are never stored in logs."""
    stripped = value.strip()
    if "@" in stripped:
        local, _, domain = stripped.partition("@")
        prefix = local[:2] if len(local) >= 2 else "*"
        return f"{prefix}***@{domain}"
    if len(stripped) <= 4:
        return "****"
    return f"***{stripped[-4:]}"


class MockNotificationProvider:
    """In-memory notification provider that never sends real SMS or email."""

    def __init__(self, *, healthy: bool = True, fail_next: bool = False) -> None:
        self.healthy = healthy
        self.fail_next = fail_next
        self.sent_requests: list[NotificationDispatchRequest] = []

    def send(self, request: NotificationDispatchRequest) -> NotificationDispatchResult:
        if self.fail_next:
            self.fail_next = False
            return NotificationDispatchResult(
                accepted=False,
                provider_name="mock",
                error_code="MOCK_TRANSIENT_FAILURE",
            )
        self.sent_requests.append(request)
        return NotificationDispatchResult(
            accepted=True,
            provider_name="mock",
            provider_message_id=f"mock-msg-{uuid4()}",
        )

    def health_check(self) -> DependencyCheck:
        if not self.healthy:
            return DependencyCheck(
                name="notification_provider",
                status="degraded",
                detail="Mock notification provider marked unhealthy.",
            )
        return DependencyCheck(
            name="notification_provider",
            status="ok",
            detail="Mock notification provider ready (real SMS disabled).",
        )


class MockContactVerificationAdapter:
    """In-memory contact verification adapter for local development and tests."""

    def __init__(self, *, healthy: bool = True) -> None:
        self.healthy = healthy
        self.challenges: list[RecordedVerificationChallenge] = []

    def send_challenge(
        self,
        *,
        contact_id: str,
        channel: str,
        destination: str,
        code: str,
    ) -> str:
        challenge_id = f"mock-verify-{uuid4()}"
        self.challenges.append(
            RecordedVerificationChallenge(
                challenge_id=challenge_id,
                contact_id=contact_id,
                channel=channel,
                destination_masked=_mask_destination(destination),
                code=code,
            )
        )
        return challenge_id

    def health_check(self) -> DependencyCheck:
        return DependencyCheck(
            name="contact_verification",
            status="ok" if self.healthy else "degraded",
            detail=(
                "Mock contact verification adapter ready."
                if self.healthy
                else "Mock contact verification adapter degraded."
            ),
        )


class MockSchedulerAdapter:
    """In-memory scheduler recording created/deleted one-time timers."""

    def __init__(self, *, healthy: bool = True) -> None:
        self.healthy = healthy
        self.schedules: dict[str, ScheduledEventRequest] = {}
        self.deleted_schedules: list[str] = []

    def schedule_once(self, request: ScheduledEventRequest) -> str:
        self.schedules[request.schedule_name] = request
        return f"arn:aws:scheduler:ap-south-1:000000000000:schedule/mock/{request.schedule_name}"

    def delete_schedule(self, schedule_name: str) -> None:
        self.schedules.pop(schedule_name, None)
        self.deleted_schedules.append(schedule_name)

    def health_check(self) -> DependencyCheck:
        return DependencyCheck(
            name="scheduler",
            status="ok" if self.healthy else "degraded",
            detail=(
                "Mock scheduler adapter ready."
                if self.healthy
                else "Mock scheduler adapter degraded."
            ),
        )


class MockOutboxQueueAdapter:
    """In-memory queue recording enqueued notification IDs."""

    def __init__(self, *, healthy: bool = True) -> None:
        self.healthy = healthy
        self.queued_items: list[tuple[str, str]] = []

    def enqueue(self, notification_id: str, *, correlation_id: str) -> str:
        self.queued_items.append((notification_id, correlation_id))
        return f"mock-sqs-{uuid4()}"

    def health_check(self) -> DependencyCheck:
        return DependencyCheck(
            name="outbox_queue",
            status="ok" if self.healthy else "degraded",
            detail=(
                "Mock outbox queue adapter ready."
                if self.healthy
                else "Mock outbox queue adapter degraded."
            ),
        )
