"""Lightweight stdlib HTTP server invoking NightShield Lambda handlers locally."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from src.handlers.health import live_handler, ready_handler
from src.handlers.me import get_me_handler
from src.repositories.memory_user_repository import InMemoryUserRepository
from src.services.user_service import UserService
from src.shared.clock import SystemClock
from src.shared.config import get_settings
from src.shared.errors import build_error_envelope
from src.shared.logging import get_logger, log_event

HandlerFn = Callable[[dict[str, Any], Any], dict[str, Any]]

_LOCAL_USER_REPOSITORY = InMemoryUserRepository()
_LOCAL_USER_SERVICE = UserService(repository=_LOCAL_USER_REPOSITORY, clock=SystemClock())


def _local_me_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    settings = get_settings()
    if settings.app_env == "local" and not settings.allow_local_auth_bypass:
        settings = settings.model_copy(update={"allow_local_auth_bypass": True})
    return get_me_handler(event, context, service=_LOCAL_USER_SERVICE, settings=settings)


ROUTES: dict[tuple[str, str], HandlerFn] = {
    ("GET", "/api/v1/health/live"): live_handler,
    ("GET", "/api/v1/health/ready"): ready_handler,
    ("GET", "/api/v1/me"): _local_me_handler,
}


def build_apigw_v2_event(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Translate a local HTTP request into an API Gateway HTTP API v2 event."""
    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "headers": headers or {},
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

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        handler = ROUTES.get((method, parsed.path))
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
