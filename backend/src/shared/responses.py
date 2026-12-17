"""API Gateway HTTP API v2 event parsing and JSON response builders."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from src.shared.errors import AppError, build_error_envelope


def extract_request_id(event: dict[str, Any]) -> str:
    """Extract API Gateway requestId or generate a fallback correlation ID."""
    request_context = event.get("requestContext")
    if isinstance(request_context, dict):
        request_id = request_context.get("requestId")
        if isinstance(request_id, str) and request_id.strip():
            return request_id
    return f"req-{uuid4()}"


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
        "body": json.dumps(body),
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
