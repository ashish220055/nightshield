"""Lambda handlers for EventBridge Scheduler reminder, deadline, and escalation events."""

from __future__ import annotations

import logging
from typing import Any

from src.domain.escalation_policy import EscalationPolicy
from src.integrations.eventbridge_scheduler import EventBridgeSchedulerAdapter
from src.integrations.interfaces import MobilePushAdapter, OutboxQueueAdapter, SchedulerAdapter
from src.integrations.mocks import (
    MockMobilePushAdapter,
    MockOutboxQueueAdapter,
    MockSchedulerAdapter,
)
from src.integrations.sns_push_adapter import SnsMobilePushAdapter
from src.integrations.sqs_queue import SqsOutboxQueueAdapter
from src.models.checkin import ScheduledEventPayload
from src.repositories.dynamo_checkin_repository import DynamoCheckInRepository
from src.repositories.dynamo_contact_repository import DynamoContactRepository
from src.repositories.dynamo_device_repository import DynamoDeviceTokenRepository
from src.repositories.dynamo_journey_repository import DynamoJourneyRepository
from src.repositories.dynamo_outbox_repository import DynamoNotificationOutboxRepository
from src.repositories.dynamo_user_repository import DynamoUserRepository
from src.services.checkin_service import CheckInService
from src.services.device_service import DeviceService
from src.services.escalation_service import EscalationService
from src.services.notification_service import NotificationService
from src.shared.clock import SystemClock
from src.shared.config import Settings, get_settings
from src.shared.logging import get_logger, log_event
from src.shared.metrics import emit_metric


def _build_scheduler_adapter(settings: Settings) -> SchedulerAdapter:
    if (
        settings.scheduler_provider == "eventbridge"
        and settings.scheduler_role_arn
        and settings.escalation_lambda_arn
    ):
        return EventBridgeSchedulerAdapter(
            schedule_group_name=settings.scheduler_group_name,
            role_arn=settings.scheduler_role_arn,
            reminder_lambda_arn=settings.reminder_lambda_arn,
            deadline_lambda_arn=settings.deadline_lambda_arn,
            escalation_lambda_arn=settings.escalation_lambda_arn,
            region=settings.aws_region,
        )
    return MockSchedulerAdapter()


def _build_queue_adapter(settings: Settings) -> OutboxQueueAdapter:
    if settings.outbox_queue_url:
        return SqsOutboxQueueAdapter(
            queue_url=settings.outbox_queue_url, region=settings.aws_region
        )
    return MockOutboxQueueAdapter()


def _build_push_adapter(settings: Settings) -> MobilePushAdapter:
    if settings.sns_fcm_platform_app_arn:
        return SnsMobilePushAdapter(
            platform_application_arn=settings.sns_fcm_platform_app_arn,
            region=settings.aws_region,
        )
    return MockMobilePushAdapter()


def build_default_scheduler_services(
    settings: Settings,
) -> tuple[CheckInService, EscalationService]:
    """Construct CheckInService and EscalationService backed by DynamoDB and SQS."""
    clock = SystemClock()
    journey_repo = DynamoJourneyRepository(
        journeys_table_name=settings.journeys_table_name,
        journey_events_table_name=settings.journey_events_table_name,
        users_table_name=settings.users_table_name,
        checkins_table_name=settings.checkins_table_name,
        region=settings.aws_region,
    )
    checkin_repo = DynamoCheckInRepository(
        table_name=settings.checkins_table_name,
        region=settings.aws_region,
    )
    user_repo = DynamoUserRepository(
        table_name=settings.users_table_name,
        region=settings.aws_region,
    )
    contact_repo = DynamoContactRepository(
        table_name=settings.trusted_contacts_table_name,
        region=settings.aws_region,
    )
    outbox_repo = DynamoNotificationOutboxRepository(
        table_name=settings.outbox_table_name,
        region=settings.aws_region,
    )
    device_service = DeviceService(
        device_repository=DynamoDeviceTokenRepository(
            table_name=settings.device_tokens_table_name,
            region=settings.aws_region,
        ),
        push_adapter=_build_push_adapter(settings),
        clock=clock,
    )
    scheduler = _build_scheduler_adapter(settings)
    notification_service = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=_build_queue_adapter(settings),
        clock=clock,
        max_attempts=settings.max_notification_attempts,
    )
    escalation_service = EscalationService(
        journey_repository=journey_repo,
        notification_service=notification_service,
        device_service=device_service,
        scheduler=scheduler,
        clock=clock,
        policy=EscalationPolicy(max_escalation_level=settings.max_escalation_level),
        schedule_prefix=f"ns-{settings.app_env}",
    )
    checkin_service = CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        scheduler=scheduler,
        notification_service=notification_service,
        device_service=device_service,
        on_overdue_callback=lambda journey, now: escalation_service.schedule_escalation_step(
            journey,
            delay_seconds=journey.grace_period_seconds,
            now=now,
        ),
        clock=clock,
        schedule_prefix=f"ns-{settings.app_env}",
    )
    return checkin_service, escalation_service


def reminder_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    checkin_service: CheckInService | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Handle EventBridge Scheduler CHECKIN_REMINDER invocation."""
    del context
    resolved_settings = settings or get_settings()
    logger = get_logger(
        __name__,
        service_name=resolved_settings.service_name,
        level=resolved_settings.log_level,
    )
    payload = ScheduledEventPayload.model_validate(event)
    service = checkin_service or build_default_scheduler_services(resolved_settings)[0]
    result = service.process_reminder_event(payload)
    if result.get("stale_ignored"):
        emit_metric(
            "StaleSchedulerEventsIgnored",
            environment=resolved_settings.app_env,
            service_name=resolved_settings.service_name,
        )
    log_event(
        logger,
        logging.INFO,
        "scheduler.reminder_processed",
        journey_id=payload.journey_id,
        event_id=payload.event_id,
        stale_ignored=result["stale_ignored"],
    )
    return result


def deadline_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    checkin_service: CheckInService | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Handle EventBridge Scheduler CHECKIN_DEADLINE invocation."""
    del context
    resolved_settings = settings or get_settings()
    logger = get_logger(
        __name__,
        service_name=resolved_settings.service_name,
        level=resolved_settings.log_level,
    )
    payload = ScheduledEventPayload.model_validate(event)
    service = checkin_service or build_default_scheduler_services(resolved_settings)[0]
    result = service.process_deadline_event(payload)
    if result.get("stale_ignored"):
        emit_metric(
            "StaleSchedulerEventsIgnored",
            environment=resolved_settings.app_env,
            service_name=resolved_settings.service_name,
        )
    elif result.get("processed") and result.get("journey_status") == "OVERDUE":
        emit_metric(
            "MissedCheckIns",
            environment=resolved_settings.app_env,
            service_name=resolved_settings.service_name,
        )
    log_event(
        logger,
        logging.INFO,
        "scheduler.deadline_processed",
        journey_id=payload.journey_id,
        event_id=payload.event_id,
        stale_ignored=result["stale_ignored"],
    )
    return result


def escalation_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    escalation_service: EscalationService | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Handle EventBridge Scheduler ESCALATION_STEP invocation."""
    del context
    resolved_settings = settings or get_settings()
    logger = get_logger(
        __name__,
        service_name=resolved_settings.service_name,
        level=resolved_settings.log_level,
    )
    payload = ScheduledEventPayload.model_validate(event)
    service = escalation_service or build_default_scheduler_services(resolved_settings)[1]
    result = service.process_escalation_event(payload)
    if result.get("stale_ignored"):
        emit_metric(
            "StaleSchedulerEventsIgnored",
            environment=resolved_settings.app_env,
            service_name=resolved_settings.service_name,
        )
    elif result.get("processed"):
        emit_metric(
            "EscalationsTriggered",
            environment=resolved_settings.app_env,
            service_name=resolved_settings.service_name,
        )
        queued_count = int(result.get("notifications_queued", 0))
        if queued_count > 0:
            emit_metric(
                "NotificationsQueued",
                value=queued_count,
                environment=resolved_settings.app_env,
                service_name=resolved_settings.service_name,
            )
    log_event(
        logger,
        logging.INFO,
        "scheduler.escalation_processed",
        journey_id=payload.journey_id,
        event_id=payload.event_id,
        stale_ignored=result["stale_ignored"],
    )
    return result
