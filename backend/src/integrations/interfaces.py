"""Protocol interfaces for cloud and external service integrations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from src.models.health import DependencyCheck


@dataclass(frozen=True)
class NotificationDispatchRequest:
    """Normalized outbound notification payload passed to providers."""

    notification_id: str
    journey_id: str
    recipient_contact_id: str
    channel: Literal["SMS", "EMAIL"]
    destination: str
    template_key: str
    message_text: str


@dataclass(frozen=True)
class NotificationDispatchResult:
    """Outcome returned by a NotificationProvider implementation."""

    accepted: bool
    provider_name: str
    provider_message_id: str | None = None
    error_code: str | None = None


@dataclass(frozen=True)
class ScheduledEventRequest:
    """Normalized one-time EventBridge Scheduler request."""

    schedule_name: str
    scheduled_for_iso: str
    event_id: str
    journey_id: str
    checkin_id: str
    expected_journey_version: int
    event_type: str


class HealthCheckable(Protocol):
    """Optional readiness check implemented by integration adapters."""

    def health_check(self) -> DependencyCheck:
        """Report adapter readiness."""
        ...


class NotificationProvider(Protocol):
    """Outbound notification adapter interface (Mock in dev/test, SNS later)."""

    def send(self, request: NotificationDispatchRequest) -> NotificationDispatchResult:
        """Dispatch a single notification and return acceptance metadata."""
        ...

    def health_check(self) -> DependencyCheck:
        """Report provider readiness."""
        ...


class ContactVerificationAdapter(Protocol):
    """Adapter for delivering trusted-contact verification challenges."""

    def send_challenge(
        self,
        *,
        contact_id: str,
        channel: Literal["SMS", "EMAIL"],
        destination: str,
        code: str,
    ) -> str:
        """Send a verification code and return a provider reference ID."""
        ...

    def health_check(self) -> DependencyCheck:
        """Report adapter readiness."""
        ...


class SchedulerAdapter(Protocol):
    """Adapter for scheduling and deleting one-time check-in/escalation timers."""

    def schedule_once(self, request: ScheduledEventRequest) -> str:
        """Create a one-time schedule and return its identifier/ARN."""
        ...

    def delete_schedule(self, schedule_name: str) -> None:
        """Best-effort deletion of an existing schedule."""
        ...

    def health_check(self) -> DependencyCheck:
        """Report adapter readiness."""
        ...


class OutboxQueueAdapter(Protocol):
    """Adapter for enqueuing notification outbox IDs to SQS (or local mock)."""

    def enqueue(self, notification_id: str, *, correlation_id: str) -> str:
        """Enqueue a notification ID for asynchronous dispatch."""
        ...

    def health_check(self) -> DependencyCheck:
        """Report adapter readiness."""
        ...
