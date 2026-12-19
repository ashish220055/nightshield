"""Lambda handler for JWT-protected /api/v1/contacts endpoints."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from src.integrations.interfaces import ContactVerificationAdapter
from src.integrations.mocks import MockContactVerificationAdapter
from src.integrations.ses_provider import SesContactVerificationAdapter
from src.models.contact import (
    ContactListResponse,
    CreateContactRequest,
    IncomingContactInviteListResponse,
    VerifyContactRequest,
)
from src.repositories.dynamo_contact_repository import DynamoContactRepository
from src.repositories.dynamo_user_repository import DynamoUserRepository
from src.services.contact_service import ContactService, default_otp_generator
from src.shared.auth import extract_authenticated_user
from src.shared.clock import SystemClock
from src.shared.config import Settings, get_settings
from src.shared.errors import NotFoundError, validation_error_from_pydantic
from src.shared.logging import get_logger, log_event
from src.shared.responses import error_response, extract_request_id, json_response, parse_json_body


def build_default_contact_service(settings: Settings) -> ContactService:
    """Construct ContactService backed by DynamoDB and configured verification adapter."""
    fixed_otp = settings.dev_mock_contact_otp.strip()
    otp_generator = (lambda: fixed_otp) if fixed_otp else default_otp_generator
    verification_adapter: ContactVerificationAdapter
    if settings.email_provider == "ses":
        verification_adapter = SesContactVerificationAdapter(
            from_address=settings.ses_from_address,
            region=settings.aws_region,
        )
    else:
        verification_adapter = MockContactVerificationAdapter()

    return ContactService(
        contact_repository=DynamoContactRepository(
            table_name=settings.trusted_contacts_table_name,
            region=settings.aws_region,
        ),
        user_repository=DynamoUserRepository(
            table_name=settings.users_table_name,
            region=settings.aws_region,
        ),
        verification_adapter=verification_adapter,
        clock=SystemClock(),
        otp_generator=otp_generator,
        max_contacts_per_user=settings.max_contacts_per_user,
        verification_ttl_seconds=settings.verification_ttl_seconds,
        max_verification_attempts=settings.max_verification_attempts,
    )


def _extract_method_and_path(event: dict[str, Any]) -> tuple[str, str]:
    method = "GET"
    raw_path = str(event.get("rawPath") or "")
    request_context = event.get("requestContext")
    if isinstance(request_context, dict):
        http_info = request_context.get("http")
        if isinstance(http_info, dict):
            if isinstance(http_info.get("method"), str):
                method = http_info["method"].upper()
            if not raw_path and isinstance(http_info.get("path"), str):
                raw_path = http_info["path"]
    return method, raw_path


def _extract_contact_id(event: dict[str, Any], raw_path: str) -> str | None:
    path_params = event.get("pathParameters")
    if isinstance(path_params, dict):
        param_id = path_params.get("id")
        if isinstance(param_id, str):
            return param_id
    parts = [part for part in raw_path.split("/") if part]
    if len(parts) >= 4 and parts[:3] == ["api", "v1", "contacts"]:
        return parts[3]
    return None


def _extract_invite_params(event: dict[str, Any], raw_path: str) -> tuple[str, str] | None:
    path_params = event.get("pathParameters")
    if isinstance(path_params, dict):
        owner_id = path_params.get("ownerUserId")
        contact_id = path_params.get("contactId")
        if isinstance(owner_id, str) and isinstance(contact_id, str):
            return owner_id, contact_id
    parts = [part for part in raw_path.split("/") if part]
    if len(parts) == 7 and parts[:4] == ["api", "v1", "contacts", "invites"]:
        return parts[4], parts[5]
    return None


def contacts_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    service: ContactService | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Dispatch /api/v1/contacts routes for authenticated callers."""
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
        contact_service = service or build_default_contact_service(resolved_settings)
        method, raw_path = _extract_method_and_path(event)

        if method == "GET" and raw_path == "/api/v1/contacts":
            items = contact_service.list_contacts(auth_user.user_id)
            log_event(logger, logging.INFO, "contacts.listed", request_id=request_id, outcome="ok")
            return json_response(
                200,
                ContactListResponse(items=items).model_dump(),
                request_id=request_id,
            )

        if method == "GET" and raw_path == "/api/v1/contacts/invites":
            invites = contact_service.list_incoming_invites(
                auth_user.user_id,
                auth_user.email,
            )
            log_event(
                logger,
                logging.INFO,
                "contacts.invites_listed",
                request_id=request_id,
                outcome="ok",
            )
            return json_response(
                200,
                IncomingContactInviteListResponse(items=invites).model_dump(),
                request_id=request_id,
            )

        invite_params = _extract_invite_params(event, raw_path)
        if method == "POST" and invite_params is not None and raw_path.endswith("/accept"):
            owner_user_id, invite_contact_id = invite_params
            accepted = contact_service.accept_invite(
                auth_user.user_id,
                auth_user.email,
                owner_user_id=owner_user_id,
                contact_id=invite_contact_id,
            )
            log_event(
                logger,
                logging.INFO,
                "contacts.invite_accepted",
                request_id=request_id,
                contact_id=invite_contact_id,
                outcome="ok",
            )
            return json_response(200, accepted.model_dump(), request_id=request_id)

        if method == "POST" and invite_params is not None and raw_path.endswith("/decline"):
            owner_user_id, invite_contact_id = invite_params
            declined = contact_service.decline_invite(
                auth_user.user_id,
                auth_user.email,
                owner_user_id=owner_user_id,
                contact_id=invite_contact_id,
            )
            log_event(
                logger,
                logging.INFO,
                "contacts.invite_declined",
                request_id=request_id,
                contact_id=invite_contact_id,
                outcome="ok",
            )
            return json_response(200, declined.model_dump(), request_id=request_id)

        if method == "POST" and raw_path == "/api/v1/contacts":
            payload = parse_json_body(event)
            try:
                create_req = CreateContactRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic(
                    "Invalid trusted contact payload.", exc
                ) from exc
            created = contact_service.create_contact(auth_user.user_id, create_req)
            log_event(
                logger,
                logging.INFO,
                "contacts.created",
                request_id=request_id,
                contact_id=created.contact_id,
                outcome="ok",
            )
            return json_response(201, created.model_dump(), request_id=request_id)

        contact_id = _extract_contact_id(event, raw_path)
        if method == "POST" and contact_id and raw_path.endswith("/verify"):
            payload = parse_json_body(event)
            try:
                verify_req = VerifyContactRequest.model_validate(payload)
            except ValidationError as exc:
                raise validation_error_from_pydantic("Invalid verification payload.", exc) from exc
            verified = contact_service.verify_contact(auth_user.user_id, contact_id, verify_req)
            log_event(
                logger,
                logging.INFO,
                "contacts.verified",
                request_id=request_id,
                contact_id=contact_id,
                outcome="ok",
            )
            return json_response(200, verified.model_dump(), request_id=request_id)

        if method == "DELETE" and contact_id:
            contact_service.delete_contact(auth_user.user_id, contact_id)
            log_event(
                logger,
                logging.INFO,
                "contacts.deleted",
                request_id=request_id,
                contact_id=contact_id,
                outcome="ok",
            )
            return json_response(
                200, {"deleted": True, "contact_id": contact_id}, request_id=request_id
            )

        raise NotFoundError(f"Route {method} {raw_path} not found.")
    except Exception as exc:
        log_event(
            logger, logging.WARNING, "contacts.failed", request_id=request_id, outcome="error"
        )
        return error_response(exc, request_id=request_id)
