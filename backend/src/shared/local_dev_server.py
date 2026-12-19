"""Lightweight stdlib HTTP server invoking NightShield Lambda handlers locally."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from src.domain.escalation_policy import EscalationPolicy
from src.handlers.contacts import contacts_handler
from src.handlers.health import live_handler, ready_handler
from src.handlers.journeys import journeys_handler
from src.handlers.me import get_me_handler
from src.handlers.public_shares import public_share_handler
from src.integrations.mocks import (
    MockContactVerificationAdapter,
    MockMobilePushAdapter,
    MockNotificationProvider,
    MockOutboxQueueAdapter,
    MockSchedulerAdapter,
)
from src.models.checkin import ScheduledEventPayload
from src.repositories.memory_checkin_repository import InMemoryCheckInRepository
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_device_repository import InMemoryDeviceTokenRepository
from src.repositories.memory_idempotency_repository import InMemoryIdempotencyRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_location_repository import InMemoryLocationRepository
from src.repositories.memory_outbox_repository import InMemoryNotificationOutboxRepository
from src.repositories.memory_share_repository import InMemoryShareRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.checkin_service import CheckInService
from src.services.contact_service import ContactService
from src.services.device_service import DeviceService
from src.services.escalation_service import EscalationService
from src.services.idempotency_service import IdempotencyService
from src.services.journey_service import JourneyService
from src.services.location_service import LocationService
from src.services.notification_service import NotificationService
from src.services.share_service import ShareService
from src.services.user_service import UserService
from src.shared.auth import extract_authenticated_user
from src.shared.clock import FrozenClock, SystemClock
from src.shared.config import Settings, get_settings
from src.shared.errors import build_error_envelope
from src.shared.logging import get_logger, log_event
from src.shared.responses import error_response, extract_request_id, json_response, parse_json_body

HandlerFn = Callable[[dict[str, Any], Any], dict[str, Any]]

_LOCAL_CLOCK = SystemClock()
_LOCAL_USER_REPOSITORY = InMemoryUserRepository()
_LOCAL_CONTACT_REPOSITORY = InMemoryContactRepository()
_LOCAL_JOURNEY_REPOSITORY = InMemoryJourneyRepository(user_repository=_LOCAL_USER_REPOSITORY)
_LOCAL_CHECKIN_REPOSITORY = InMemoryCheckInRepository(journey_repository=_LOCAL_JOURNEY_REPOSITORY)
_LOCAL_OUTBOX_REPOSITORY = InMemoryNotificationOutboxRepository()
_LOCAL_LOCATION_REPOSITORY = InMemoryLocationRepository(clock=_LOCAL_CLOCK)
_LOCAL_SHARE_REPOSITORY = InMemoryShareRepository()
_LOCAL_DEVICE_REPOSITORY = InMemoryDeviceTokenRepository()
_LOCAL_IDEMPOTENCY_REPOSITORY = InMemoryIdempotencyRepository(clock=_LOCAL_CLOCK)
_LOCAL_VERIFICATION_ADAPTER = MockContactVerificationAdapter()
_LOCAL_SCHEDULER_ADAPTER = MockSchedulerAdapter()
_LOCAL_NOTIFICATION_PROVIDER = MockNotificationProvider()
_LOCAL_OUTBOX_QUEUE = MockOutboxQueueAdapter()
_LOCAL_PUSH_ADAPTER = MockMobilePushAdapter()
_LOCAL_USER_SERVICE = UserService(repository=_LOCAL_USER_REPOSITORY, clock=_LOCAL_CLOCK)
_LOCAL_DEVICE_SERVICE = DeviceService(
    device_repository=_LOCAL_DEVICE_REPOSITORY,
    push_adapter=_LOCAL_PUSH_ADAPTER,
    clock=_LOCAL_CLOCK,
)
_LOCAL_CONTACT_SERVICE = ContactService(
    contact_repository=_LOCAL_CONTACT_REPOSITORY,
    user_repository=_LOCAL_USER_REPOSITORY,
    verification_adapter=_LOCAL_VERIFICATION_ADAPTER,
    clock=_LOCAL_CLOCK,
)
_LOCAL_NOTIFICATION_SERVICE = NotificationService(
    outbox_repository=_LOCAL_OUTBOX_REPOSITORY,
    contact_repository=_LOCAL_CONTACT_REPOSITORY,
    journey_repository=_LOCAL_JOURNEY_REPOSITORY,
    user_repository=_LOCAL_USER_REPOSITORY,
    queue=_LOCAL_OUTBOX_QUEUE,
    provider=_LOCAL_NOTIFICATION_PROVIDER,
    device_service=_LOCAL_DEVICE_SERVICE,
    clock=_LOCAL_CLOCK,
)
_LOCAL_CHECKIN_SERVICE = CheckInService(
    journey_repository=_LOCAL_JOURNEY_REPOSITORY,
    checkin_repository=_LOCAL_CHECKIN_REPOSITORY,
    user_repository=_LOCAL_USER_REPOSITORY,
    scheduler=_LOCAL_SCHEDULER_ADAPTER,
    notification_service=_LOCAL_NOTIFICATION_SERVICE,
    device_service=_LOCAL_DEVICE_SERVICE,
    clock=_LOCAL_CLOCK,
)
_LOCAL_JOURNEY_SERVICE = JourneyService(
    journey_repository=_LOCAL_JOURNEY_REPOSITORY,
    user_repository=_LOCAL_USER_REPOSITORY,
    contact_repository=_LOCAL_CONTACT_REPOSITORY,
    checkin_repository=_LOCAL_CHECKIN_REPOSITORY,
    checkin_service=_LOCAL_CHECKIN_SERVICE,
    notification_service=_LOCAL_NOTIFICATION_SERVICE,
    clock=_LOCAL_CLOCK,
)
_LOCAL_IDEMPOTENCY_SERVICE = IdempotencyService(
    repository=_LOCAL_IDEMPOTENCY_REPOSITORY,
    clock=_LOCAL_CLOCK,
)
_LOCAL_LOCATION_SERVICE = LocationService(
    journey_repository=_LOCAL_JOURNEY_REPOSITORY,
    location_repository=_LOCAL_LOCATION_REPOSITORY,
    clock=_LOCAL_CLOCK,
)
_LOCAL_SHARE_SERVICE = ShareService(
    share_repository=_LOCAL_SHARE_REPOSITORY,
    journey_repository=_LOCAL_JOURNEY_REPOSITORY,
    location_repository=_LOCAL_LOCATION_REPOSITORY,
    clock=_LOCAL_CLOCK,
)

_CONTACT_INVITE_ACTION_PATTERN = re.compile(
    r"^/api/v1/contacts/invites/([^/]+)/([^/]+)/(accept|decline)$"
)
_CONTACT_VERIFY_PATTERN = re.compile(r"^/api/v1/contacts/([^/]+)/verify$")
_CONTACT_ITEM_PATTERN = re.compile(r"^/api/v1/contacts/([^/]+)$")
_JOURNEY_SUB_PATTERN = re.compile(
    r"^/api/v1/journeys/([^/]+)/"
    r"(events|notifications|shares|location|location-consent|start|check-ins|safe-arrival|cancel|sos)$"
)
_JOURNEY_SHARE_ITEM_PATTERN = re.compile(r"^/api/v1/journeys/([^/]+)/shares/([^/]+)$")
_PUBLIC_SHARE_PATTERN = re.compile(r"^/api/v1/public/shares/([^/]+)$")
_JOURNEY_ITEM_PATTERN = re.compile(r"^/api/v1/journeys/([^/]+)$")
_ME_DEVICE_ITEM_PATTERN = re.compile(r"^/api/v1/me/devices/([^/]+)$")


def _local_settings() -> Settings:
    settings = get_settings()
    if settings.app_env == "local" and not settings.allow_local_auth_bypass:
        return settings.model_copy(update={"allow_local_auth_bypass": True})
    return settings


def _local_me_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return get_me_handler(
        event,
        context,
        service=_LOCAL_USER_SERVICE,
        device_service=_LOCAL_DEVICE_SERVICE,
        settings=_local_settings(),
    )


def _local_contacts_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return contacts_handler(
        event,
        context,
        service=_LOCAL_CONTACT_SERVICE,
        settings=_local_settings(),
    )


def _local_journeys_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    response = journeys_handler(
        event,
        context,
        journey_service=_LOCAL_JOURNEY_SERVICE,
        checkin_service=_LOCAL_CHECKIN_SERVICE,
        idempotency_service=_LOCAL_IDEMPOTENCY_SERVICE,
        notification_service=_LOCAL_NOTIFICATION_SERVICE,
        location_service=_LOCAL_LOCATION_SERVICE,
        share_service=_LOCAL_SHARE_SERVICE,
        settings=_local_settings(),
    )
    _drain_local_outbox()
    return response


def _local_public_share_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return public_share_handler(
        event,
        context,
        share_service=_LOCAL_SHARE_SERVICE,
        settings=_local_settings(),
    )


def _drain_local_outbox() -> None:
    while _LOCAL_OUTBOX_QUEUE.queued_items:
        notif_id, _ = _LOCAL_OUTBOX_QUEUE.queued_items.pop(0)
        _LOCAL_NOTIFICATION_SERVICE.dispatch_notification(notif_id)


def _local_simulate_escalation_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Local-dev-only endpoint simulating escalation + mock outbox delivery."""
    del context
    request_id = extract_request_id(event)
    settings = _local_settings()
    try:
        auth_user = extract_authenticated_user(event, settings=settings)
        payload = parse_json_body(event)
        journey_id = str(payload.get("journey_id", "")).strip()
        journey = _LOCAL_JOURNEY_SERVICE.get_journey(auth_user.user_id, journey_id)

        sim_clock = FrozenClock(datetime.now(UTC))
        scheduled_iso = sim_clock.utc_now_iso()
        sim_clock.advance(5)

        sim_notif = NotificationService(
            outbox_repository=_LOCAL_OUTBOX_REPOSITORY,
            contact_repository=_LOCAL_CONTACT_REPOSITORY,
            journey_repository=_LOCAL_JOURNEY_REPOSITORY,
            user_repository=_LOCAL_USER_REPOSITORY,
            queue=_LOCAL_OUTBOX_QUEUE,
            provider=_LOCAL_NOTIFICATION_PROVIDER,
            clock=sim_clock,
        )
        esc_service = EscalationService(
            journey_repository=_LOCAL_JOURNEY_REPOSITORY,
            notification_service=sim_notif,
            device_service=_LOCAL_DEVICE_SERVICE,
            scheduler=_LOCAL_SCHEDULER_ADAPTER,
            clock=sim_clock,
            policy=EscalationPolicy(max_escalation_level=settings.max_escalation_level),
        )
        result = esc_service.process_escalation_event(
            ScheduledEventPayload(
                event_id=f"sim-esc-{uuid4()}",
                journey_id=journey.journey_id,
                checkin_id=journey.current_checkin_id or "escalation",
                expected_journey_version=journey.version,
                event_type="ESCALATION_STEP",
                scheduled_for=scheduled_iso,
            )
        )
        _drain_local_outbox()
        return json_response(200, result, request_id=request_id)
    except Exception as exc:
        return error_response(exc, request_id=request_id)


def _local_mock_notifications_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del event, context
    rendered = [
        {
            "notification_id": req.notification_id,
            "journey_id": req.journey_id,
            "channel": req.channel,
            "template_key": req.template_key,
            "message_text": req.message_text,
        }
        for req in _LOCAL_NOTIFICATION_PROVIDER.sent_requests[-20:]
    ]
    return json_response(200, {"items": rendered})


def _local_simulate_deadline_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Local-dev-only endpoint simulating a missed check-in deadline for manual demos."""
    del context
    request_id = extract_request_id(event)
    settings = _local_settings()
    try:
        auth_user = extract_authenticated_user(event, settings=settings)
        payload = parse_json_body(event)
        journey_id = str(payload.get("journey_id", "")).strip()
        journey = _LOCAL_JOURNEY_SERVICE.get_journey(auth_user.user_id, journey_id)
        if not journey.current_checkin:
            return json_response(
                200,
                {"processed": False, "stale_ignored": True},
                request_id=request_id,
            )

        due_dt = datetime.fromisoformat(journey.current_checkin.due_at.replace("Z", "+00:00"))
        sim_clock = FrozenClock(due_dt)
        sim_clock.advance(5)
        sim_service = CheckInService(
            journey_repository=_LOCAL_JOURNEY_REPOSITORY,
            checkin_repository=_LOCAL_CHECKIN_REPOSITORY,
            user_repository=_LOCAL_USER_REPOSITORY,
            scheduler=_LOCAL_SCHEDULER_ADAPTER,
            device_service=_LOCAL_DEVICE_SERVICE,
            clock=sim_clock,
        )
        result = sim_service.process_deadline_event(
            ScheduledEventPayload(
                event_id=f"sim-{uuid4()}",
                journey_id=journey.journey_id,
                checkin_id=journey.current_checkin.checkin_id,
                expected_journey_version=journey.version,
                event_type="CHECKIN_DEADLINE",
                scheduled_for=journey.current_checkin.due_at,
            )
        )
        return json_response(200, result, request_id=request_id)
    except Exception as exc:
        return error_response(exc, request_id=request_id)


def _local_mock_verifications_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del event, context
    challenges = [
        {
            "challenge_id": item.challenge_id,
            "contact_id": item.contact_id,
            "channel": item.channel,
            "destination_masked": item.destination_masked,
            "code": item.code,
        }
        for item in _LOCAL_VERIFICATION_ADAPTER.challenges[-10:]
    ]
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps({"items": challenges}),
    }


def _local_mock_pushes_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del event, context
    pushes = [
        {
            "endpoint_arn": item.endpoint_arn,
            "title": item.title,
            "body": item.body,
            "data": item.data,
        }
        for item in _LOCAL_PUSH_ADAPTER.sent_pushes[-20:]
    ]
    return json_response(200, {"items": pushes})


def _resolve_route(method: str, path: str) -> tuple[HandlerFn | None, dict[str, str]]:
    static_routes: dict[tuple[str, str], HandlerFn] = {
        ("GET", "/api/v1/health/live"): live_handler,
        ("GET", "/api/v1/health/ready"): ready_handler,
        ("GET", "/api/v1/me"): _local_me_handler,
        ("PATCH", "/api/v1/me"): _local_me_handler,
        ("POST", "/api/v1/me/devices"): _local_me_handler,
        ("GET", "/api/v1/contacts"): _local_contacts_handler,
        ("GET", "/api/v1/contacts/invites"): _local_contacts_handler,
        ("POST", "/api/v1/contacts"): _local_contacts_handler,
        ("GET", "/api/v1/journeys"): _local_journeys_handler,
        ("POST", "/api/v1/journeys"): _local_journeys_handler,
        ("GET", "/api/v1/dev/mock-verifications"): _local_mock_verifications_handler,
        ("GET", "/api/v1/dev/mock-notifications"): _local_mock_notifications_handler,
        ("GET", "/api/v1/dev/mock-pushes"): _local_mock_pushes_handler,
        ("POST", "/api/v1/dev/simulate-deadline"): _local_simulate_deadline_handler,
        ("POST", "/api/v1/dev/simulate-escalation"): _local_simulate_escalation_handler,
    }
    if (method, path) in static_routes:
        return static_routes[(method, path)], {}

    if method == "POST":
        invite_action_match = _CONTACT_INVITE_ACTION_PATTERN.match(path)
        if invite_action_match:
            return _local_contacts_handler, {
                "ownerUserId": invite_action_match.group(1),
                "contactId": invite_action_match.group(2),
            }
        verify_match = _CONTACT_VERIFY_PATTERN.match(path)
        if verify_match:
            return _local_contacts_handler, {"id": verify_match.group(1)}
        journey_action_match = _JOURNEY_SUB_PATTERN.match(path)
        if journey_action_match and journey_action_match.group(2) not in (
            "events",
            "notifications",
        ):
            return _local_journeys_handler, {"id": journey_action_match.group(1)}

    if method == "GET":
        public_match = _PUBLIC_SHARE_PATTERN.match(path)
        if public_match:
            return _local_public_share_handler, {"token": public_match.group(1)}
        journey_events_match = _JOURNEY_SUB_PATTERN.match(path)
        if journey_events_match and journey_events_match.group(2) in (
            "events",
            "notifications",
            "shares",
        ):
            return _local_journeys_handler, {"id": journey_events_match.group(1)}
        journey_item_match = _JOURNEY_ITEM_PATTERN.match(path)
        if journey_item_match:
            return _local_journeys_handler, {"id": journey_item_match.group(1)}

    if method == "PATCH":
        consent_match = _JOURNEY_SUB_PATTERN.match(path)
        if consent_match and consent_match.group(2) == "location-consent":
            return _local_journeys_handler, {"id": consent_match.group(1)}

    if method == "DELETE":
        share_item_match = _JOURNEY_SHARE_ITEM_PATTERN.match(path)
        if share_item_match:
            return _local_journeys_handler, {
                "id": share_item_match.group(1),
                "shareId": share_item_match.group(2),
            }
        item_match = _CONTACT_ITEM_PATTERN.match(path)
        if item_match:
            return _local_contacts_handler, {"id": item_match.group(1)}
        device_match = _ME_DEVICE_ITEM_PATTERN.match(path)
        if device_match:
            return _local_me_handler, {"deviceId": device_match.group(1)}

    return None, {}


def build_apigw_v2_event(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: str | None = None,
    path_parameters: dict[str, str] | None = None,
    query_parameters: dict[str, str] | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Translate a local HTTP request into an API Gateway HTTP API v2 event."""
    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "headers": headers or {},
        "pathParameters": path_parameters or {},
        "queryStringParameters": query_parameters or {},
        "requestContext": {
            "requestId": request_id or f"local-{uuid4()}",
            "http": {"method": method, "path": path},
        },
        "body": body,
        "isBase64Encoded": False,
    }


class LocalApiHandler(BaseHTTPRequestHandler):
    """HTTP request handler dispatching local API requests to Lambda handlers."""

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress default stderr logging; structured logger handles output.
        del format, args

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type, Authorization, Idempotency-Key",
        )

    def _read_body(self) -> str | None:
        length_header = self.headers.get("Content-Length")
        if not length_header:
            return None
        try:
            content_length = int(length_header)
        except ValueError:
            return None
        if content_length <= 0:
            return None
        return self.rfile.read(content_length).decode("utf-8")

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        query_params = {k: v[-1] for k, v in parse_qs(parsed.query).items() if v}
        handler, path_params = _resolve_route(method, parsed.path)
        request_id = f"local-{uuid4()}"

        if handler is None:
            payload = json.dumps(
                build_error_envelope(
                    code="NOT_FOUND",
                    message=f"Route {method} {parsed.path} not found.",
                    request_id=request_id,
                )
            ).encode("utf-8")
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(payload)
            return

        event = build_apigw_v2_event(
            method,
            parsed.path,
            headers={k.lower(): v for k, v in self.headers.items()},
            body=self._read_body(),
            path_parameters=path_params,
            query_parameters=query_params,
            request_id=request_id,
        )
        result = handler(event, None)
        status_code = int(result.get("statusCode", 500))
        response_headers = result.get("headers", {})
        body_bytes = str(result.get("body", "{}")).encode("utf-8")

        self.send_response(status_code)
        for key, value in response_headers.items():
            self.send_header(str(key), str(value))
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(body_bytes)


def main() -> None:
    """Start the local HTTP server for frontend/backend integration."""
    settings = get_settings()
    logger = get_logger(__name__, service_name=settings.service_name, level=settings.log_level)
    server = ThreadingHTTPServer(
        (settings.local_server_host, settings.local_server_port),
        LocalApiHandler,
    )
    log_event(
        logger,
        logging.INFO,
        "local_server.started",
        host=settings.local_server_host,
        port=settings.local_server_port,
        environment=settings.app_env,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
