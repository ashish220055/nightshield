"""Lambda handler for JWT-protected GET /api/v1/me."""

from __future__ import annotations

import logging
from typing import Any

from src.repositories.dynamo_user_repository import DynamoUserRepository
from src.services.user_service import UserService
from src.shared.auth import extract_authenticated_user
from src.shared.clock import SystemClock
from src.shared.config import Settings, get_settings
from src.shared.logging import get_logger, log_event
from src.shared.responses import error_response, extract_request_id, json_response


def build_default_user_service(settings: Settings) -> UserService:
    """Construct UserService backed by DynamoDB Users table."""
    repository = DynamoUserRepository(
        table_name=settings.users_table_name,
        region=settings.aws_region,
    )
    return UserService(repository=repository, clock=SystemClock())


def get_me_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    service: UserService | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Handle GET /api/v1/me for an authenticated traveller."""
    del context
    resolved_settings = settings or get_settings()
    request_id = extract_request_id(event)
    logger = get_logger(
        __name__,
        service_name=resolved_settings.service_name,
        level=resolved_settings.log_level,
    )

    try:
        auth_user = extract_authenticated_user(event, settings=resolved_settings)
        user_service = service or build_default_user_service(resolved_settings)
        profile = user_service.get_or_create_me(auth_user)
        log_event(logger, logging.INFO, "me.fetched", request_id=request_id, outcome="ok")
        return json_response(200, profile.model_dump(), request_id=request_id)
    except Exception as exc:
        log_event(logger, logging.WARNING, "me.failed", request_id=request_id, outcome="error")
        return error_response(exc, request_id=request_id)
