"""Public Lambda handler for GET /api/v1/public/shares/{token}."""

from __future__ import annotations

import logging
from typing import Any

from src.repositories.dynamo_journey_repository import DynamoJourneyRepository
from src.repositories.dynamo_location_repository import DynamoLocationRepository
from src.repositories.dynamo_share_repository import DynamoShareRepository
from src.services.share_service import ShareService
from src.shared.clock import SystemClock
from src.shared.config import Settings, get_settings
from src.shared.logging import get_logger, log_event
from src.shared.responses import error_response, extract_request_id, json_response


def build_default_public_share_service(settings: Settings) -> ShareService:
    """Construct ShareService backed by DynamoDB for public read-only share access."""
    clock = SystemClock()
    return ShareService(
        share_repository=DynamoShareRepository(
            table_name=settings.share_links_table_name,
            region=settings.aws_region,
        ),
        journey_repository=DynamoJourneyRepository(
            journeys_table_name=settings.journeys_table_name,
            journey_events_table_name=settings.journey_events_table_name,
            users_table_name=settings.users_table_name,
            checkins_table_name=settings.checkins_table_name,
            region=settings.aws_region,
        ),
        location_repository=DynamoLocationRepository(
            table_name=settings.journey_locations_table_name,
            clock=clock,
            region=settings.aws_region,
        ),
        clock=clock,
        location_stale_seconds=settings.location_stale_seconds,
    )


def _extract_token(event: dict[str, Any]) -> str:
    path_params = event.get("pathParameters")
    if isinstance(path_params, dict):
        token = path_params.get("token")
        if isinstance(token, str):
            return token
    raw_path = str(event.get("rawPath") or "")
    parts = [part for part in raw_path.split("/") if part]
    if len(parts) >= 5 and parts[:4] == ["api", "v1", "public", "shares"]:
        return parts[4]
    return ""


def public_share_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    share_service: ShareService | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Handle unauthenticated GET /api/v1/public/shares/{token} without logging raw tokens."""
    del context
    resolved_settings = settings or get_settings()
    request_id = extract_request_id(event)
    logger = get_logger(
        __name__,
        service_name=resolved_settings.service_name,
        level=resolved_settings.log_level,
    )

    try:
        token = _extract_token(event)
        service = share_service or build_default_public_share_service(resolved_settings)
        payload = service.get_public_share(token)
        log_event(
            logger,
            logging.INFO,
            "public_share.read",
            request_id=request_id,
            status=payload.status,
            has_location=payload.location is not None,
            outcome="ok",
        )
        return json_response(200, payload.model_dump(), request_id=request_id)
    except Exception as exc:
        log_event(logger, logging.WARNING, "public_share.denied", request_id=request_id)
        return error_response(exc, request_id=request_id)
