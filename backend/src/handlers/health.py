"""Lambda handlers for /api/v1/health/live and /api/v1/health/ready."""

from __future__ import annotations

import logging
from typing import Any

from src.integrations.interfaces import HealthCheckable
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
    MockSchedulerAdapter,
)
from src.repositories.dynamo_user_repository import DynamoHealthCheck
from src.services.health_service import HealthService
from src.shared.clock import Clock, SystemClock
from src.shared.config import Settings, get_settings
from src.shared.logging import get_logger, log_event
from src.shared.responses import error_response, extract_request_id, json_response


def build_default_health_service(
    *,
    settings: Settings | None = None,
    clock: Clock | None = None,
) -> HealthService:
    """Construct HealthService wired with mock adapters and optional DynamoDB check."""
    resolved_settings = settings or get_settings()
    dependencies: list[HealthCheckable] = [
        MockNotificationProvider(),
        MockContactVerificationAdapter(),
        MockSchedulerAdapter(),
        MockOutboxQueueAdapter(),
    ]
    if resolved_settings.enable_dynamodb_check:
        dependencies.append(
            DynamoHealthCheck(
                table_name=resolved_settings.users_table_name,
                region=resolved_settings.aws_region,
            )
        )
    return HealthService(
        settings=resolved_settings,
        clock=clock or SystemClock(),
        dependencies=dependencies,
    )


def live_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    service: HealthService | None = None,
) -> dict[str, Any]:
    """Handle GET /api/v1/health/live."""
    del context
    request_id = extract_request_id(event)
    settings = get_settings()
    logger = get_logger(__name__, service_name=settings.service_name, level=settings.log_level)

    try:
        health_service = service or build_default_health_service(settings=settings)
        result = health_service.check_live()
        log_event(logger, logging.INFO, "health.live", request_id=request_id, outcome="ok")
        return json_response(200, result.model_dump(), request_id=request_id)
    except Exception as exc:  # pragma: no cover - defensive boundary
        log_event(logger, logging.ERROR, "health.live.failed", request_id=request_id)
        return error_response(exc, request_id=request_id)


def ready_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    service: HealthService | None = None,
) -> dict[str, Any]:
    """Handle GET /api/v1/health/ready."""
    del context
    request_id = extract_request_id(event)
    settings = get_settings()
    logger = get_logger(__name__, service_name=settings.service_name, level=settings.log_level)

    try:
        health_service = service or build_default_health_service(settings=settings)
        result = health_service.check_ready()
        log_event(logger, logging.INFO, "health.ready", request_id=request_id, outcome="ok")
        return json_response(200, result.model_dump(), request_id=request_id)
    except Exception as exc:
        log_event(logger, logging.WARNING, "health.ready.degraded", request_id=request_id)
        return error_response(exc, request_id=request_id)
