"""Lambda handler for JWT-protected GET and PATCH /api/v1/me."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from src.integrations.interfaces import MobilePushAdapter
from src.integrations.mocks import MockMobilePushAdapter
from src.integrations.sns_push_adapter import SnsMobilePushAdapter
from src.models.device import RegisterDeviceRequest
from src.models.user import UpdateMeRequest
from src.repositories.dynamo_device_repository import DynamoDeviceTokenRepository
from src.repositories.dynamo_user_repository import DynamoUserRepository
from src.services.device_service import DeviceService
from src.services.user_service import UserService
from src.shared.auth import extract_authenticated_user
from src.shared.clock import SystemClock
from src.shared.config import Settings, get_settings
from src.shared.errors import NotFoundError, validation_error_from_pydantic
from src.shared.logging import get_logger, log_event
from src.shared.responses import error_response, extract_request_id, json_response, parse_json_body


def _build_push_adapter(settings: Settings) -> MobilePushAdapter:
    if settings.sns_fcm_platform_app_arn:
        return SnsMobilePushAdapter(
            platform_application_arn=settings.sns_fcm_platform_app_arn,
            region=settings.aws_region,
        )
    return MockMobilePushAdapter()


def build_default_user_service(settings: Settings) -> UserService:
    """Construct UserService backed by DynamoDB Users table."""
    repository = DynamoUserRepository(
        table_name=settings.users_table_name,
        region=settings.aws_region,
    )
    return UserService(repository=repository, clock=SystemClock())


def build_default_device_service(settings: Settings) -> DeviceService:
    """Construct DeviceService backed by DynamoDB DeviceTokens and SNS Push."""
    return DeviceService(
        device_repository=DynamoDeviceTokenRepository(
            table_name=settings.device_tokens_table_name,
            region=settings.aws_region,
        ),
        push_adapter=_build_push_adapter(settings),
        clock=SystemClock(),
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


def _extract_device_id(event: dict[str, Any], raw_path: str) -> str | None:
    path_params = event.get("pathParameters")
    if isinstance(path_params, dict):
        device_id = path_params.get("deviceId")
        if isinstance(device_id, str) and device_id.strip():
            return device_id.strip()
    parts = [part for part in raw_path.split("/") if part]
    if len(parts) == 5 and parts[:4] == ["api", "v1", "me", "devices"]:
        return parts[4]
    return None


def get_me_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    service: UserService | None = None,
    device_service: DeviceService | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Handle /api/v1/me and /api/v1/me/devices routes for authenticated callers."""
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
        method, raw_path = _extract_method_and_path(event)

        if method == "POST" and raw_path.endswith("/devices"):
            d_service = device_service or build_default_device_service(resolved_settings)
            payload = parse_json_body(event)
            try:
                reg_req = RegisterDeviceRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic(
                    "Invalid device registration payload.", exc
                ) from exc
            reg_resp = d_service.register_device(auth_user.user_id, reg_req)
            log_event(
                logger,
                logging.INFO,
                "me.device_registered",
                request_id=request_id,
                device_id=reg_resp.device_id,
                outcome="ok",
            )
            return json_response(200, reg_resp.model_dump(), request_id=request_id)

        if method == "DELETE" and "/me/devices/" in raw_path:
            device_id = _extract_device_id(event, raw_path)
            if not device_id:
                raise NotFoundError("Device not found.")
            d_service = device_service or build_default_device_service(resolved_settings)
            del_resp = d_service.deregister_device(auth_user.user_id, device_id)
            log_event(
                logger,
                logging.INFO,
                "me.device_deregistered",
                request_id=request_id,
                device_id=device_id,
                deleted=del_resp.deleted,
                outcome="ok",
            )
            return json_response(200, del_resp.model_dump(), request_id=request_id)

        user_service = service or build_default_user_service(resolved_settings)
        if method == "PATCH":
            payload = parse_json_body(event)
            try:
                update_req = UpdateMeRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic(
                    "Invalid profile update payload.", exc
                ) from exc
            profile = user_service.update_me(auth_user, update_req)
            log_event(logger, logging.INFO, "me.updated", request_id=request_id, outcome="ok")
            return json_response(200, profile.model_dump(), request_id=request_id)

        profile = user_service.get_or_create_me(auth_user)
        log_event(logger, logging.INFO, "me.fetched", request_id=request_id, outcome="ok")
        return json_response(200, profile.model_dump(), request_id=request_id)
    except Exception as exc:
        log_event(logger, logging.WARNING, "me.failed", request_id=request_id, outcome="error")
        return error_response(exc, request_id=request_id)
