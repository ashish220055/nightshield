"""Lambda handler for JWT-protected /api/v1/journeys and check-in endpoints."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from src.integrations.eventbridge_scheduler import EventBridgeSchedulerAdapter
from src.integrations.interfaces import SchedulerAdapter
from src.integrations.mocks import MockSchedulerAdapter
from src.models.checkin import ConfirmCheckInRequest
from src.models.journey import CancelJourneyRequest, CreateJourneyRequest, JourneyEventListResponse
from src.models.notification import NotificationHistoryResponse
from src.repositories.dynamo_checkin_repository import DynamoCheckInRepository
from src.repositories.dynamo_contact_repository import DynamoContactRepository
from src.repositories.dynamo_idempotency_repository import DynamoIdempotencyRepository
from src.repositories.dynamo_journey_repository import DynamoJourneyRepository
from src.repositories.dynamo_outbox_repository import DynamoNotificationOutboxRepository
from src.repositories.dynamo_user_repository import DynamoUserRepository
from src.services.checkin_service import CheckInService
from src.services.idempotency_service import IdempotencyService, validate_idempotency_key
from src.services.journey_service import JourneyService
from src.services.notification_service import NotificationService
from src.shared.auth import extract_authenticated_user
from src.shared.clock import SystemClock
from src.shared.config import Settings, get_settings
from src.shared.errors import NotFoundError, validation_error_from_pydantic
from src.shared.logging import get_logger, log_event
from src.shared.responses import error_response, extract_request_id, json_response, parse_json_body


def _build_scheduler_adapter(settings: Settings) -> SchedulerAdapter:
    if (
        settings.scheduler_provider == "eventbridge"
        and settings.scheduler_role_arn
        and settings.reminder_lambda_arn
        and settings.deadline_lambda_arn
    ):
        return EventBridgeSchedulerAdapter(
            schedule_group_name=settings.scheduler_group_name,
            role_arn=settings.scheduler_role_arn,
            reminder_lambda_arn=settings.reminder_lambda_arn,
            deadline_lambda_arn=settings.deadline_lambda_arn,
            region=settings.aws_region,
        )
    return MockSchedulerAdapter()


def build_default_journey_services(
    settings: Settings,
) -> tuple[JourneyService, CheckInService, IdempotencyService, NotificationService]:
    """Construct Journey, CheckIn, Idempotency, and Notification services backed by DynamoDB."""
    clock = SystemClock()
    journey_repo = DynamoJourneyRepository(
        journeys_table_name=settings.journeys_table_name,
        journey_events_table_name=settings.journey_events_table_name,
        users_table_name=settings.users_table_name,
        checkins_table_name=settings.checkins_table_name,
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
    checkin_repo = DynamoCheckInRepository(
        table_name=settings.checkins_table_name,
        region=settings.aws_region,
    )
    outbox_repo = DynamoNotificationOutboxRepository(
        table_name=settings.outbox_table_name,
        region=settings.aws_region,
    )
    notification_service = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        clock=clock,
        max_attempts=settings.max_notification_attempts,
    )
    checkin_service = CheckInService(
        journey_repository=journey_repo,
        checkin_repository=checkin_repo,
        user_repository=user_repo,
        scheduler=_build_scheduler_adapter(settings),
        notification_service=notification_service,
        clock=clock,
        schedule_prefix=f"ns-{settings.app_env}",
    )
    journey_service = JourneyService(
        journey_repository=journey_repo,
        user_repository=user_repo,
        contact_repository=contact_repo,
        checkin_repository=checkin_repo,
        checkin_service=checkin_service,
        notification_service=notification_service,
        clock=clock,
    )
    idempotency_service = IdempotencyService(
        repository=DynamoIdempotencyRepository(
            table_name=settings.idempotency_table_name,
            clock=clock,
            region=settings.aws_region,
        ),
        clock=clock,
        ttl_seconds=settings.idempotency_ttl_seconds,
    )
    return journey_service, checkin_service, idempotency_service, notification_service


def _extract_method_and_path(event: dict[str, Any]) -> tuple[str, str]:
    method = "GET"
    raw_path = str(event.get("rawPath") or "")
    request_context = event.get("requestContext")
    if isinstance(request_context, dict):
        http_info = request_context.get("http")
        if isinstance(http_info, dict):
            raw_method = http_info.get("method")
            if isinstance(raw_method, str):
                method = raw_method.upper()
            raw_http_path = http_info.get("path")
            if not raw_path and isinstance(raw_http_path, str):
                raw_path = raw_http_path
    return method, raw_path


def _extract_journey_id(event: dict[str, Any], raw_path: str) -> str | None:
    path_params = event.get("pathParameters")
    if isinstance(path_params, dict):
        param_id = path_params.get("id")
        if isinstance(param_id, str):
            return param_id
    parts = [part for part in raw_path.split("/") if part]
    if len(parts) >= 4 and parts[:3] == ["api", "v1", "journeys"]:
        return parts[3]
    return None


def _get_header(event: dict[str, Any], name: str) -> str | None:
    headers = event.get("headers")
    if not isinstance(headers, dict):
        return None
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target and isinstance(value, str):
            return value
    return None


def _parse_limit(event: dict[str, Any]) -> int:
    query = event.get("queryStringParameters")
    if isinstance(query, dict):
        raw_limit = query.get("limit")
        if isinstance(raw_limit, str) and raw_limit.isdigit():
            return int(raw_limit)
    return 20


def _parse_next_token(event: dict[str, Any]) -> str | None:
    query = event.get("queryStringParameters")
    if isinstance(query, dict):
        token = query.get("next_token")
        if isinstance(token, str) and token.strip():
            return token.strip()
    return None


def journeys_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    journey_service: JourneyService | None = None,
    checkin_service: CheckInService | None = None,
    idempotency_service: IdempotencyService | None = None,
    notification_service: NotificationService | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Dispatch /api/v1/journeys routes for authenticated callers."""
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
        if (
            journey_service is None
            or checkin_service is None
            or idempotency_service is None
            or notification_service is None
        ):
            def_journey, def_checkin, def_idem, def_notif = build_default_journey_services(
                resolved_settings
            )
            j_service = journey_service or def_journey
            c_service = checkin_service or def_checkin
            i_service = idempotency_service or def_idem
            n_service = notification_service or def_notif
        else:
            j_service = journey_service
            c_service = checkin_service
            i_service = idempotency_service
            n_service = notification_service

        method, raw_path = _extract_method_and_path(event)

        if method == "POST" and raw_path == "/api/v1/journeys":
            idem_key = validate_idempotency_key(
                _get_header(event, "Idempotency-Key"),
                required=True,
            )
            payload = parse_json_body(event)
            try:
                create_req = CreateJourneyRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic("Invalid journey payload.", exc) from exc

            status_code, body, replayed = i_service.execute(
                user_id=auth_user.user_id,
                operation="create_journey",
                client_key=idem_key,
                request_payload=payload,
                action=lambda: (201, j_service.create_journey(auth_user, create_req).model_dump()),
            )
            log_event(
                logger,
                logging.INFO,
                "journeys.created",
                request_id=request_id,
                journey_id=body.get("journey_id"),
                replayed=replayed,
                outcome="ok",
            )
            return json_response(status_code, body, request_id=request_id)

        if method == "GET" and raw_path == "/api/v1/journeys":
            result = j_service.list_journeys(
                auth_user.user_id,
                limit=_parse_limit(event),
                next_token=_parse_next_token(event),
            )
            log_event(logger, logging.INFO, "journeys.listed", request_id=request_id, outcome="ok")
            return json_response(200, result.model_dump(), request_id=request_id)

        journey_id = _extract_journey_id(event, raw_path)
        if not journey_id:
            raise NotFoundError(f"Route {method} {raw_path} not found.")

        if method == "GET" and raw_path.endswith("/events"):
            events = j_service.list_journey_events(auth_user.user_id, journey_id)
            log_event(
                logger,
                logging.INFO,
                "journeys.events_listed",
                request_id=request_id,
                journey_id=journey_id,
                outcome="ok",
            )
            return json_response(
                200,
                JourneyEventListResponse(items=events).model_dump(),
                request_id=request_id,
            )

        if method == "GET" and raw_path.endswith("/notifications"):
            items = n_service.list_journey_notifications(auth_user.user_id, journey_id)
            log_event(
                logger,
                logging.INFO,
                "journeys.notifications_listed",
                request_id=request_id,
                journey_id=journey_id,
                outcome="ok",
            )
            return json_response(
                200,
                NotificationHistoryResponse(items=items).model_dump(),
                request_id=request_id,
            )

        if method == "GET":
            journey = j_service.get_journey(auth_user.user_id, journey_id)
            log_event(
                logger,
                logging.INFO,
                "journeys.fetched",
                request_id=request_id,
                journey_id=journey_id,
                outcome="ok",
            )
            return json_response(200, journey.model_dump(), request_id=request_id)

        if method == "POST" and raw_path.endswith("/check-ins"):
            raw_body = event.get("body")
            payload = parse_json_body(event) if raw_body else {}
            try:
                confirm_req = ConfirmCheckInRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic("Invalid check-in payload.", exc) from exc

            confirmed = c_service.confirm_checkin(auth_user.user_id, journey_id, confirm_req)
            log_event(
                logger,
                logging.INFO,
                "journeys.checkin_confirmed",
                request_id=request_id,
                journey_id=journey_id,
                outcome="ok",
            )
            return json_response(200, confirmed.model_dump(), request_id=request_id)

        if method == "POST" and raw_path.endswith("/start"):
            idem_key = validate_idempotency_key(
                _get_header(event, "Idempotency-Key"),
                required=False,
            )
            status_code, body, _ = i_service.execute(
                user_id=auth_user.user_id,
                operation=f"start_journey:{journey_id}",
                client_key=idem_key,
                request_payload={"journey_id": journey_id},
                action=lambda: (
                    200,
                    j_service.start_journey(auth_user.user_id, journey_id).model_dump(),
                ),
            )
            log_event(
                logger,
                logging.INFO,
                "journeys.started",
                request_id=request_id,
                journey_id=journey_id,
                outcome="ok",
            )
            return json_response(status_code, body, request_id=request_id)

        if method == "POST" and raw_path.endswith("/safe-arrival"):
            idem_key = validate_idempotency_key(
                _get_header(event, "Idempotency-Key"),
                required=False,
            )
            status_code, body, _ = i_service.execute(
                user_id=auth_user.user_id,
                operation=f"safe_arrival:{journey_id}",
                client_key=idem_key,
                request_payload={"journey_id": journey_id},
                action=lambda: (
                    200,
                    j_service.mark_safe_arrival(auth_user.user_id, journey_id).model_dump(),
                ),
            )
            log_event(
                logger,
                logging.INFO,
                "journeys.safe_arrival",
                request_id=request_id,
                journey_id=journey_id,
                outcome="ok",
            )
            return json_response(status_code, body, request_id=request_id)

        if method == "POST" and raw_path.endswith("/cancel"):
            idem_key = validate_idempotency_key(
                _get_header(event, "Idempotency-Key"),
                required=False,
            )
            raw_body = event.get("body")
            payload = parse_json_body(event) if raw_body else {}
            try:
                cancel_req = CancelJourneyRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic("Invalid cancel payload.", exc) from exc

            status_code, body, _ = i_service.execute(
                user_id=auth_user.user_id,
                operation=f"cancel_journey:{journey_id}",
                client_key=idem_key,
                request_payload={"journey_id": journey_id, **payload},
                action=lambda: (
                    200,
                    j_service.cancel_journey(
                        auth_user.user_id, journey_id, cancel_req
                    ).model_dump(),
                ),
            )
            log_event(
                logger,
                logging.INFO,
                "journeys.cancelled",
                request_id=request_id,
                journey_id=journey_id,
                outcome="ok",
            )
            return json_response(status_code, body, request_id=request_id)

        raise NotFoundError(f"Route {method} {raw_path} not found.")
    except Exception as exc:
        log_event(
            logger, logging.WARNING, "journeys.failed", request_id=request_id, outcome="error"
        )
        return error_response(exc, request_id=request_id)
