"""API Gateway HTTP API v2 event parsing and JSON response builders."""

from __future__ import annotations

import base64
import json
from decimal import Decimal
from typing import Any
from uuid import uuid4

from src.shared.errors import AppError, ValidationAppError, build_error_envelope


def parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    """Decode and validate an API Gateway JSON request body as an object."""
    raw_body = event.get("body")
    if raw_body is None or raw_body == "":
        raise ValidationAppError("Request body is required.")
    if not isinstance(raw_body, str):
        raise ValidationAppError("Request body must be a JSON string.")

    if event.get("isBase64Encoded"):
        try:
            raw_body = base64.b64decode(raw_body).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValidationAppError("Invalid base64 request body.") from exc

    try:
        parsed = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise ValidationAppError("Request body must be valid JSON.") from exc

    if not isinstance(parsed, dict):
        raise ValidationAppError("Request body must be a JSON object.")
    return parsed


def extract_request_id(event: dict[str, Any]) -> str:
    """Extract API Gateway requestId or generate a fallback correlation ID."""
    request_context = event.get("requestContext")
    if isinstance(request_context, dict):
        request_id = request_context.get("requestId")
        if isinstance(request_id, str) and request_id.strip():
            return request_id
    return f"req-{uuid4()}"


def _json_default(value: Any) -> Any:
    """Convert DynamoDB Decimal instances cleanly during JSON serialization."""
    if isinstance(value, Decimal):
        return int(value) if value == int(value) else float(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def json_response(
    status_code: int,
    body: dict[str, Any],
    *,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Return an API Gateway HTTP API v2 Lambda proxy response."""
    headers = {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
    }
    if request_id:
        headers["X-Request-Id"] = request_id

    return {
        "statusCode": status_code,
        "headers": headers,
        "body": json.dumps(body, default=_json_default),
    }


def error_response(exc: Exception, *, request_id: str) -> dict[str, Any]:
    """Convert an application or unexpected exception into a safe error response."""
    if isinstance(exc, AppError):
        return json_response(
            exc.status_code,
            build_error_envelope(
                code=exc.code,
                message=exc.message,
                request_id=request_id,
                details=exc.details,
            ),
            request_id=request_id,
        )

    return json_response(
        500,
        build_error_envelope(
            code="INTERNAL_ERROR",
            message="An unexpected internal error occurred.",
            request_id=request_id,
        ),
        request_id=request_id,
    )
