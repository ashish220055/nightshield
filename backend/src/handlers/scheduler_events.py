"""Lambda handlers for EventBridge Scheduler reminder and deadline events."""

from __future__ import annotations

import logging
from typing import Any

from src.models.checkin import ScheduledEventPayload
from src.repositories.dynamo_checkin_repository import DynamoCheckInRepository
from src.repositories.dynamo_journey_repository import DynamoJourneyRepository
from src.repositories.dynamo_user_repository import DynamoUserRepository
from src.services.checkin_service import CheckInService
from src.shared.clock import SystemClock
from src.shared.config import Settings, get_settings
from src.shared.logging import get_logger, log_event


def build_default_checkin_service(settings: Settings) -> CheckInService:
    """Construct CheckInService backed by DynamoDB for asynchronous scheduler processors."""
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
    return CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        clock=SystemClock(),
    )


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
    service = checkin_service or build_default_checkin_service(resolved_settings)
    result = service.process_reminder_event(payload)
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
    service = checkin_service or build_default_checkin_service(resolved_settings)
    result = service.process_deadline_event(payload)
    log_event(
        logger,
        logging.INFO,
        "scheduler.deadline_processed",
        journey_id=payload.journey_id,
        event_id=payload.event_id,
        stale_ignored=result["stale_ignored"],
    )
    return result
