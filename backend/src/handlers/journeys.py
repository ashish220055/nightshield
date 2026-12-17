"""Lambda handler for JWT-protected /api/v1/journeys and check-in endpoints."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from src.integrations.eventbridge_scheduler import EventBridgeSchedulerAdapter
from src.integrations.interfaces import OutboxQueueAdapter, SchedulerAdapter
from src.integrations.mocks import MockOutboxQueueAdapter, MockSchedulerAdapter
from src.integrations.sqs_queue import SqsOutboxQueueAdapter
from src.models.checkin import ConfirmCheckInRequest
from src.models.journey import (
    CancelJourneyRequest,
    CreateJourneyRequest,
    JourneyEventListResponse,
    TriggerSosRequest,
)
from src.models.location import LocationConsentRequest, SubmitLocationRequest
from src.models.notification import NotificationHistoryResponse
from src.models.share import CreateShareRequest, ShareListResponse
from src.repositories.dynamo_checkin_repository import DynamoCheckInRepository
from src.repositories.dynamo_contact_repository import DynamoContactRepository
from src.repositories.dynamo_idempotency_repository import DynamoIdempotencyRepository
from src.repositories.dynamo_journey_repository import DynamoJourneyRepository
from src.repositories.dynamo_location_repository import DynamoLocationRepository
from src.repositories.dynamo_outbox_repository import DynamoNotificationOutboxRepository
from src.repositories.dynamo_share_repository import DynamoShareRepository
from src.repositories.dynamo_user_repository import DynamoUserRepository
from src.services.checkin_service import CheckInService
from src.services.idempotency_service import IdempotencyService, validate_idempotency_key
from src.services.journey_service import JourneyService
from src.services.location_service import LocationService
from src.services.notification_service import NotificationService
from src.services.share_service import ShareService
from src.shared.auth import extract_authenticated_user
from src.shared.clock import SystemClock
from src.shared.config import Settings, get_settings
from src.shared.errors import NotFoundError, validation_error_from_pydantic
from src.shared.logging import get_logger, log_event
from src.shared.metrics import emit_metric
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


def _build_queue_adapter(settings: Settings) -> OutboxQueueAdapter:
    if settings.outbox_queue_url:
        return SqsOutboxQueueAdapter(
            queue_url=settings.outbox_queue_url,
            region=settings.aws_region,
        )
    return MockOutboxQueueAdapter()


def build_default_journey_services(
    settings: Settings,
) -> tuple[
    JourneyService,
    CheckInService,
    IdempotencyService,
    NotificationService,
    LocationService,
    ShareService,
]:
    """Construct Journey, CheckIn, Idempotency, Notification, Location, and Share services."""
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
    location_repo = DynamoLocationRepository(
        table_name=settings.journey_locations_table_name,
        clock=clock,
        region=settings.aws_region,
    )
    share_repo = DynamoShareRepository(
        table_name=settings.share_links_table_name,
        region=settings.aws_region,
    )
    notification_service = NotificationService(
        outbox_repository=outbox_repo,
        contact_repository=contact_repo,
        journey_repository=journey_repo,
        user_repository=user_repo,
        queue=_build_queue_adapter(settings),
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
    location_service = LocationService(
        journey_repository=journey_repo,
        location_repository=location_repo,
        clock=clock,
        min_interval_seconds=settings.location_min_interval_seconds,
        retention_seconds=settings.location_retention_seconds,
    )
    share_service = ShareService(
        share_repository=share_repo,
        journey_repository=journey_repo,
        location_repository=location_repo,
        clock=clock,
        location_stale_seconds=settings.location_stale_seconds,
    )
    return (
        journey_service,
        checkin_service,
        idempotency_service,
        notification_service,
        location_service,
        share_service,
    )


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


def _extract_share_id(event: dict[str, Any], raw_path: str) -> str | None:
    path_params = event.get("pathParameters")
    if isinstance(path_params, dict):
        share_id = path_params.get("shareId")
        if isinstance(share_id, str):
            return share_id
    parts = [part for part in raw_path.split("/") if part]
    if len(parts) == 6 and parts[:3] == ["api", "v1", "journeys"] and parts[4] == "shares":
        return parts[5]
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
    location_service: LocationService | None = None,
    share_service: ShareService | None = None,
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
            or location_service is None
            or share_service is None
        ):
            def_j, def_c, def_i, def_n, def_l, def_s = build_default_journey_services(
                resolved_settings
            )
            j_service = journey_service or def_j
            c_service = checkin_service or def_c
            i_service = idempotency_service or def_i
            n_service = notification_service or def_n
            l_service = location_service or def_l
            s_service = share_service or def_s
        else:
            j_service = journey_service
            c_service = checkin_service
            i_service = idempotency_service
            n_service = notification_service
            l_service = location_service
            s_service = share_service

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
            if not replayed:
                emit_metric(
                    "JourneysCreated",
                    environment=resolved_settings.app_env,
                    service_name=resolved_settings.service_name,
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

        if method == "GET" and raw_path.endswith("/shares"):
            shares = s_service.list_shares(auth_user.user_id, journey_id)
            log_event(
                logger,
                logging.INFO,
                "journeys.shares_listed",
                request_id=request_id,
                journey_id=journey_id,
                outcome="ok",
            )
            return json_response(
                200,
                ShareListResponse(items=shares).model_dump(),
                request_id=request_id,
            )

        if method == "POST" and raw_path.endswith("/location"):
            payload = parse_json_body(event)
            try:
                loc_req = SubmitLocationRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic("Invalid location payload.", exc) from exc
            loc_resp = l_service.submit_location(auth_user.user_id, journey_id, loc_req)
            emit_metric(
                "LocationUpdatesAccepted",
                environment=resolved_settings.app_env,
                service_name=resolved_settings.service_name,
            )
            log_event(
                logger,
                logging.INFO,
                "journeys.location_accepted",
                request_id=request_id,
                journey_id=journey_id,
                outcome="ok",
            )
            return json_response(200, loc_resp.model_dump(), request_id=request_id)

        if method == "PATCH" and raw_path.endswith("/location-consent"):
            payload = parse_json_body(event)
            try:
                consent_req = LocationConsentRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic("Invalid consent payload.", exc) from exc
            updated_j = j_service.update_location_consent(
                auth_user.user_id,
                journey_id,
                enabled=consent_req.enabled,
            )
            log_event(
                logger,
                logging.INFO,
                "journeys.location_consent_updated",
                request_id=request_id,
                journey_id=journey_id,
                enabled=consent_req.enabled,
                outcome="ok",
            )
            return json_response(200, updated_j.model_dump(), request_id=request_id)

        if method == "POST" and raw_path.endswith("/shares"):
            raw_body = event.get("body")
            payload = parse_json_body(event) if raw_body else {}
            try:
                share_req = CreateShareRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic("Invalid share payload.", exc) from exc
            created_share = s_service.create_share(auth_user.user_id, journey_id, share_req)
            log_event(
                logger,
                logging.INFO,
                "journeys.share_created",
                request_id=request_id,
                journey_id=journey_id,
                share_id=created_share.share_id,
                outcome="ok",
            )
            return json_response(201, created_share.model_dump(), request_id=request_id)

        share_id = _extract_share_id(event, raw_path)
        if method == "DELETE" and share_id:
            revoked = s_service.revoke_share(auth_user.user_id, journey_id, share_id)
            log_event(
                logger,
                logging.INFO,
                "journeys.share_revoked",
                request_id=request_id,
                journey_id=journey_id,
                share_id=share_id,
                outcome="ok",
            )
            return json_response(200, revoked.model_dump(), request_id=request_id)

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
            emit_metric(
                "CheckInsReceived",
                environment=resolved_settings.app_env,
                service_name=resolved_settings.service_name,
            )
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

        if method == "POST" and raw_path.endswith("/sos"):
            idem_key = validate_idempotency_key(
                _get_header(event, "Idempotency-Key"),
                required=True,
            )
            payload = parse_json_body(event)
            try:
                sos_req = TriggerSosRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic("Invalid SOS payload.", exc) from exc

            status_code, body, replayed = i_service.execute(
                user_id=auth_user.user_id,
                operation=f"trigger_sos:{journey_id}",
                client_key=idem_key,
                request_payload={"journey_id": journey_id, **payload},
                action=lambda: (
                    200,
                    j_service.trigger_sos(auth_user.user_id, journey_id, sos_req).model_dump(),
                ),
            )
            if not replayed:
                emit_metric(
                    "SosTriggered",
                    environment=resolved_settings.app_env,
                    service_name=resolved_settings.service_name,
                )
                emit_metric(
                    "EscalationsTriggered",
                    environment=resolved_settings.app_env,
                    service_name=resolved_settings.service_name,
                )
            log_event(
                logger,
                logging.INFO,
                "journeys.sos_triggered",
                request_id=request_id,
                journey_id=journey_id,
                replayed=replayed,
                outcome="ok",
            )
            return json_response(status_code, body, request_id=request_id)

        raise NotFoundError(f"Route {method} {raw_path} not found.")
    except Exception as exc:
        log_event(
            logger, logging.WARNING, "journeys.failed", request_id=request_id, outcome="error"
        )
        return error_response(exc, request_id=request_id)
