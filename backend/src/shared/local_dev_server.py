"""Lightweight stdlib HTTP server invoking NightShield Lambda handlers locally."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from src.handlers.contacts import contacts_handler
from src.handlers.health import live_handler, ready_handler
from src.handlers.journeys import journeys_handler
from src.handlers.me import get_me_handler
from src.integrations.mocks import MockContactVerificationAdapter
from src.repositories.memory_contact_repository import InMemoryContactRepository
from src.repositories.memory_idempotency_repository import InMemoryIdempotencyRepository
from src.repositories.memory_journey_repository import InMemoryJourneyRepository
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.contact_service import ContactService
from src.services.idempotency_service import IdempotencyService
from src.services.journey_service import JourneyService
from src.services.user_service import UserService
from src.shared.clock import SystemClock
from src.shared.config import Settings, get_settings
from src.shared.errors import build_error_envelope
from src.shared.logging import get_logger, log_event

HandlerFn = Callable[[dict[str, Any], Any], dict[str, Any]]

_LOCAL_CLOCK = SystemClock()
_LOCAL_USER_REPOSITORY = InMemoryUserRepository()
_LOCAL_CONTACT_REPOSITORY = InMemoryContactRepository()
_LOCAL_JOURNEY_REPOSITORY = InMemoryJourneyRepository(user_repository=_LOCAL_USER_REPOSITORY)
_LOCAL_IDEMPOTENCY_REPOSITORY = InMemoryIdempotencyRepository(clock=_LOCAL_CLOCK)
_LOCAL_VERIFICATION_ADAPTER = MockContactVerificationAdapter()
_LOCAL_USER_SERVICE = UserService(repository=_LOCAL_USER_REPOSITORY, clock=_LOCAL_CLOCK)
_LOCAL_CONTACT_SERVICE = ContactService(
    contact_repository=_LOCAL_CONTACT_REPOSITORY,
    user_repository=_LOCAL_USER_REPOSITORY,
    verification_adapter=_LOCAL_VERIFICATION_ADAPTER,
    clock=_LOCAL_CLOCK,
)
_LOCAL_JOURNEY_SERVICE = JourneyService(
    journey_repository=_LOCAL_JOURNEY_REPOSITORY,
    user_repository=_LOCAL_USER_REPOSITORY,
    contact_repository=_LOCAL_CONTACT_REPOSITORY,
    clock=_LOCAL_CLOCK,
)
_LOCAL_IDEMPOTENCY_SERVICE = IdempotencyService(
    repository=_LOCAL_IDEMPOTENCY_REPOSITORY,
    clock=_LOCAL_CLOCK,
)

_CONTACT_VERIFY_PATTERN = re.compile(r"^/api/v1/contacts/([^/]+)/verify$")
_CONTACT_ITEM_PATTERN = re.compile(r"^/api/v1/contacts/([^/]+)$")
_JOURNEY_SUB_PATTERN = re.compile(r"^/api/v1/journeys/([^/]+)/(events|start|safe-arrival|cancel)$")
_JOURNEY_ITEM_PATTERN = re.compile(r"^/api/v1/journeys/([^/]+)$")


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
    return journeys_handler(
        event,
        context,
        journey_service=_LOCAL_JOURNEY_SERVICE,
        idempotency_service=_LOCAL_IDEMPOTENCY_SERVICE,
        settings=_local_settings(),
    )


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


def _resolve_route(method: str, path: str) -> tuple[HandlerFn | None, dict[str, str]]:
    static_routes: dict[tuple[str, str], HandlerFn] = {
        ("GET", "/api/v1/health/live"): live_handler,
        ("GET", "/api/v1/health/ready"): ready_handler,
        ("GET", "/api/v1/me"): _local_me_handler,
        ("PATCH", "/api/v1/me"): _local_me_handler,
        ("GET", "/api/v1/contacts"): _local_contacts_handler,
        ("POST", "/api/v1/contacts"): _local_contacts_handler,
        ("GET", "/api/v1/journeys"): _local_journeys_handler,
        ("POST", "/api/v1/journeys"): _local_journeys_handler,
        ("GET", "/api/v1/dev/mock-verifications"): _local_mock_verifications_handler,
    }
    if (method, path) in static_routes:
        return static_routes[(method, path)], {}

    if method == "POST":
        verify_match = _CONTACT_VERIFY_PATTERN.match(path)
        if verify_match:
            return _local_contacts_handler, {"id": verify_match.group(1)}
        journey_action_match = _JOURNEY_SUB_PATTERN.match(path)
        if journey_action_match and journey_action_match.group(2) != "events":
            return _local_journeys_handler, {"id": journey_action_match.group(1)}

    if method == "GET":
        journey_events_match = _JOURNEY_SUB_PATTERN.match(path)
        if journey_events_match and journey_events_match.group(2) == "events":
            return _local_journeys_handler, {"id": journey_events_match.group(1)}
        journey_item_match = _JOURNEY_ITEM_PATTERN.match(path)
        if journey_item_match:
            return _local_journeys_handler, {"id": journey_item_match.group(1)}

    if method == "DELETE":
        item_match = _CONTACT_ITEM_PATTERN.match(path)
        if item_match:
            return _local_contacts_handler, {"id": item_match.group(1)}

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
