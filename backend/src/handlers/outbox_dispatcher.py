"""SQS batch dispatcher Lambda for NotificationOutbox delivery."""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from src.integrations.interfaces import NotificationProvider
from src.integrations.mocks import MockNotificationProvider
from src.integrations.sns_provider import SnsNotificationProvider
from src.repositories.dynamo_contact_repository import DynamoContactRepository
from src.repositories.dynamo_journey_repository import DynamoJourneyRepository
from src.repositories.dynamo_outbox_repository import DynamoNotificationOutboxRepository
from src.repositories.dynamo_user_repository import DynamoUserRepository
from src.services.notification_service import NotificationService
from src.shared.clock import SystemClock
from src.shared.config import Settings, get_settings
from src.shared.logging import get_logger, log_event
from src.shared.metrics import emit_metric


def _build_provider(settings: Settings) -> NotificationProvider:
    if settings.notification_provider == "sns":
        return SnsNotificationProvider(
            enable_real_sms=settings.enable_real_sms,
            topic_arn=os.getenv("SNS_TOPIC_ARN", ""),
            region=settings.aws_region,
        )
    return MockNotificationProvider()


def build_default_notification_service(settings: Settings) -> NotificationService:
    """Construct NotificationService backed by DynamoDB and configured provider."""
    clock = SystemClock()
    return NotificationService(
        outbox_repository=DynamoNotificationOutboxRepository(
            table_name=settings.outbox_table_name,
            region=settings.aws_region,
        ),
        contact_repository=DynamoContactRepository(
            table_name=settings.trusted_contacts_table_name,
            region=settings.aws_region,
        ),
        journey_repository=DynamoJourneyRepository(
            journeys_table_name=settings.journeys_table_name,
            journey_events_table_name=settings.journey_events_table_name,
            users_table_name=settings.users_table_name,
            checkins_table_name=settings.checkins_table_name,
            region=settings.aws_region,
        ),
        user_repository=DynamoUserRepository(
            table_name=settings.users_table_name,
            region=settings.aws_region,
        ),
        provider=_build_provider(settings),
        clock=clock,
        max_attempts=settings.max_notification_attempts,
    )


def outbox_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    notification_service: NotificationService | None = None,
    settings: Settings | None = None,
) -> dict[str, list[dict[str, str]]]:
    """Process SQS NotificationDispatchQueue records with partial batch failures."""
    del context
    resolved_settings = settings or get_settings()
    logger = get_logger(
        __name__,
        service_name=resolved_settings.service_name,
        level=resolved_settings.log_level,
    )
    service = notification_service or build_default_notification_service(resolved_settings)

    failures: list[dict[str, str]] = []
    for record in event.get("Records", []):
        message_id = str(record.get("messageId", ""))
        try:
            payload = json.loads(str(record.get("body", "{}")))
            notification_id = str(payload.get("notification_id", "")).strip()
            if not notification_id:
                continue
            succeeded = service.dispatch_notification(notification_id)
            emit_metric(
                "NotificationsSent" if succeeded else "NotificationsFailed",
                environment=resolved_settings.app_env,
                service_name=resolved_settings.service_name,
            )
            if not succeeded and message_id:
                failures.append({"itemIdentifier": message_id})
        except Exception:
            emit_metric(
                "NotificationsFailed",
                environment=resolved_settings.app_env,
                service_name=resolved_settings.service_name,
            )
            log_event(
                logger,
                logging.ERROR,
                "outbox.record_exception",
                message_id=message_id,
            )
            if message_id:
                failures.append({"itemIdentifier": message_id})

    return {"batchItemFailures": failures}
