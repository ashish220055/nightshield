"""Notification outbox queuing, dispatch, retry handling, and history service."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any
from uuid import uuid4

from src.domain.escalation_policy import build_deterministic_notification_id
from src.domain.notification_templates import TemplateKey, render_notification_message
from src.integrations.interfaces import (
    NotificationDispatchRequest,
    NotificationProvider,
    OutboxQueueAdapter,
)
from src.models.contact import NotificationChannel, TrustedContact
from src.models.journey import Journey, JourneyEvent
from src.models.notification import NotificationHistoryItem, NotificationOutboxItem
from src.repositories.interfaces import (
    ContactRepository,
    JourneyRepository,
    NotificationOutboxRepository,
    UserRepository,
)
from src.services.device_service import DeviceService
from src.shared.clock import Clock, SystemClock, format_utc_iso
from src.shared.errors import NotFoundError
from src.shared.logging import get_logger, log_event


class NotificationService:
    """Coordinate deterministic outbox creation, SQS enqueue, and provider dispatch."""

    def __init__(
        self,
        *,
        outbox_repository: NotificationOutboxRepository,
        contact_repository: ContactRepository,
        journey_repository: JourneyRepository,
        user_repository: UserRepository | None = None,
        queue: OutboxQueueAdapter | None = None,
        provider: NotificationProvider | None = None,
        device_service: DeviceService | None = None,
        clock: Clock | None = None,
        max_attempts: int = 3,
    ) -> None:
        self._outbox = outbox_repository
        self._contacts = contact_repository
        self._journeys = journey_repository
        self._users = user_repository
        self._queue = queue
        self._provider = provider
        self._device_service = device_service
        self._clock = clock or SystemClock()
        self._max_attempts = max_attempts
        self._logger = get_logger(__name__)

    def queue_for_verified_contacts(
        self,
        journey: Journey,
        *,
        event_id: str,
        template_key: TemplateKey,
        payload_extra: dict[str, Any] | None = None,
    ) -> list[str]:
        """Persist deterministic outbox items for verified contacts and enqueue dispatch."""
        now_iso = self._clock.utc_now_iso()
        traveller_name = self._resolve_traveller_name(journey.user_id)
        contacts_by_id = {c.contact_id: c for c in self._contacts.list_by_user(journey.user_id)}

        queued_ids: list[str] = []
        for contact_id in journey.contact_ids:
            contact = contacts_by_id.get(contact_id)
            if contact is None or contact.verification_status != "VERIFIED":
                continue

            for channel in contact.notification_channels:
                destination = self._resolve_channel_destination(contact, channel)
                if not destination:
                    continue

                notification_id = build_deterministic_notification_id(
                    event_id=event_id,
                    recipient_contact_id=contact_id,
                    channel=channel,
                )
                payload = {
                    "traveller_name": traveller_name,
                    "destination_label": journey.destination_label,
                    **(payload_extra or {}),
                }
                item = NotificationOutboxItem(
                    notification_id=notification_id,
                    journey_id=journey.journey_id,
                    user_id=journey.user_id,
                    event_id=event_id,
                    recipient_contact_id=contact_id,
                    channel=channel,
                    template_key=template_key,
                    payload=payload,
                    status="PENDING",
                    attempt_count=0,
                    created_at=now_iso,
                    updated_at=now_iso,
                )
                created = self._outbox.create_if_absent(item)
                existing = item if created else self._outbox.get_by_id(notification_id)
                if (
                    existing is not None
                    and existing.status == "PENDING"
                    and self._queue is not None
                ):
                    self._queue.enqueue(notification_id, correlation_id=event_id)
                    queued_ids.append(notification_id)
                elif created:
                    queued_ids.append(notification_id)
        return queued_ids

    def dispatch_notification(self, notification_id: str) -> bool:
        """Claim and deliver one outbox item; return True if handled, False to retry/DLQ."""
        if self._provider is None:
            return False

        existing = self._outbox.get_by_id(notification_id)
        if existing is None:
            return True
        if existing.status == "SENT":
            return True

        now = self._clock.utc_now()
        now_iso = format_utc_iso(now)
        claimed = self._outbox.claim_for_sending(
            notification_id,
            max_attempts=self._max_attempts,
            now_iso=now_iso,
        )
        if claimed is None:
            latest = self._outbox.get_by_id(notification_id)
            return latest is not None and latest.status == "SENT"

        contact = self._contacts.get_by_id(claimed.user_id, claimed.recipient_contact_id)
        if contact is None or contact.verification_status != "VERIFIED":
            self._outbox.mark_failed(
                notification_id,
                error_code="CONTACT_NOT_VERIFIED",
                next_attempt_at=None,
                updated_at=now_iso,
            )
            return True

        destination = self._resolve_channel_destination(contact, claimed.channel)
        if not destination:
            self._outbox.mark_failed(
                notification_id,
                error_code="MISSING_DESTINATION",
                next_attempt_at=None,
                updated_at=now_iso,
            )
            return True

        message_text = render_notification_message(claimed.template_key, claimed.payload)
        if claimed.channel == "PUSH":
            return self._dispatch_contact_push(
                claimed=claimed,
                linked_user_id=destination,
                message_text=message_text,
                now_iso=now_iso,
            )
        dispatch_req = NotificationDispatchRequest(
            notification_id=claimed.notification_id,
            journey_id=claimed.journey_id,
            recipient_contact_id=claimed.recipient_contact_id,
            channel=claimed.channel,
            destination=destination,
            template_key=claimed.template_key,
            message_text=message_text,
        )

        try:
            result = self._provider.send(dispatch_req)
        except Exception:
            error_code = "PROVIDER_EXCEPTION"
        else:
            if result.accepted:
                self._outbox.mark_sent(
                    notification_id,
                    provider_message_id=result.provider_message_id,
                    updated_at=now_iso,
                )
                log_event(
                    self._logger,
                    logging.INFO,
                    "notification.sent",
                    journey_id=claimed.journey_id,
                    notification_id=notification_id,
                    channel=claimed.channel,
                    outcome="ok",
                )
                return True
            error_code = result.error_code or "PROVIDER_REJECTED"

        exhausted = claimed.attempt_count >= self._max_attempts
        next_attempt_iso = (
            None
            if exhausted
            else format_utc_iso(
                now + timedelta(seconds=30 * (2 ** max(0, claimed.attempt_count - 1)))
            )
        )
        self._outbox.mark_failed(
            notification_id,
            error_code=error_code,
            next_attempt_at=next_attempt_iso,
            updated_at=now_iso,
        )
        log_event(
            self._logger,
            logging.WARNING,
            "notification.failed",
            journey_id=claimed.journey_id,
            notification_id=notification_id,
            attempt_count=claimed.attempt_count,
            error_code=error_code,
            exhausted=exhausted,
        )
        if exhausted:
            self._record_failure_event(claimed, error_code=error_code, occurred_at=now_iso)
        return False

    def list_journey_notifications(
        self,
        user_id: str,
        journey_id: str,
    ) -> list[NotificationHistoryItem]:
        journey = self._journeys.get_by_id(journey_id)
        if journey is None or journey.user_id != user_id:
            raise NotFoundError("Journey not found.")
        records = self._outbox.list_by_journey(journey_id)
        return [NotificationHistoryItem.from_record(item) for item in records]

    def _dispatch_contact_push(
        self,
        *,
        claimed: NotificationOutboxItem,
        linked_user_id: str,
        message_text: str,
        now_iso: str,
    ) -> bool:
        if self._device_service is None:
            self._outbox.mark_failed(
                claimed.notification_id,
                error_code="PUSH_ADAPTER_NOT_CONFIGURED",
                next_attempt_at=None,
                updated_at=now_iso,
            )
            return True

        title = (
            "NightShield Urgent SOS Alert"
            if claimed.template_key == "SOS_ALERT"
            else "NightShield Safety Notice"
        )
        sent_count = self._device_service.notify_user_devices(
            linked_user_id,
            title=title,
            body=message_text,
            data={
                "event_type": claimed.template_key,
                "journey_id": claimed.journey_id,
                "recipient_role": "TRUSTED_CONTACT",
            },
        )
        if sent_count > 0:
            self._outbox.mark_sent(
                claimed.notification_id,
                provider_message_id=f"fcm:{sent_count}-devices",
                updated_at=now_iso,
            )
            log_event(
                self._logger,
                logging.INFO,
                "notification.sent",
                journey_id=claimed.journey_id,
                notification_id=claimed.notification_id,
                channel="PUSH",
                outcome="ok",
            )
            return True

        self._outbox.mark_failed(
            claimed.notification_id,
            error_code="NO_REGISTERED_DEVICES",
            next_attempt_at=None,
            updated_at=now_iso,
        )
        log_event(
            self._logger,
            logging.INFO,
            "notification.push_no_devices",
            journey_id=claimed.journey_id,
            notification_id=claimed.notification_id,
        )
        return True

    @staticmethod
    def _resolve_channel_destination(
        contact: TrustedContact,
        channel: NotificationChannel,
    ) -> str | None:
        if channel == "SMS":
            return contact.phone_e164
        if channel == "PUSH":
            return contact.linked_user_id
        return contact.email

    def _resolve_traveller_name(self, user_id: str) -> str:
        if self._users is None:
            return "A NightShield traveller"
        profile = self._users.get_by_id(user_id)
        if profile is None or not profile.display_name.strip():
            return "A NightShield traveller"
        return profile.display_name.strip()

    def _record_failure_event(
        self,
        item: NotificationOutboxItem,
        *,
        error_code: str,
        occurred_at: str,
    ) -> None:
        event_id = str(uuid4())
        event = JourneyEvent(
            journey_id=item.journey_id,
            occurred_at_event_id=f"{occurred_at}#{event_id}",
            event_id=event_id,
            event_type="NOTIFICATION_DISPATCH_FAILED",
            actor_type="SYSTEM",
            summary=f"Notification delivery exhausted retries ({item.channel}).",
            metadata={
                "notification_id": item.notification_id,
                "channel": item.channel,
                "error_code": error_code,
                "attempt_count": item.attempt_count,
            },
            occurred_at=occurred_at,
        )
        self._journeys.append_event(event)
