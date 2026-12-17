"""Unit tests for error envelope serialization and HTTP mapping."""

from __future__ import annotations

import json

from src.shared.errors import ConflictError, ValidationAppError
from src.shared.responses import error_response


def test_domain_error_maps_to_expected_status_and_envelope() -> None:
    exc = ConflictError("Active journey already exists.", code="ACTIVE_JOURNEY_EXISTS")
    response = error_response(exc, request_id="req-abc")
    body = json.loads(response["body"])

    assert response["statusCode"] == 409
    assert response["headers"]["X-Request-Id"] == "req-abc"
    assert body == {
        "error": {
            "code": "ACTIVE_JOURNEY_EXISTS",
            "message": "Active journey already exists.",
            "request_id": "req-abc",
            "details": {},
        }
    }


def test_unexpected_exception_masks_internal_details() -> None:
    exc = RuntimeError("internal database password leaked")
    response = error_response(exc, request_id="req-xyz")
    body = json.loads(response["body"])

    assert response["statusCode"] == 500
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert "password" not in response["body"]


def test_validation_error_uses_422_status() -> None:
    exc = ValidationAppError("Invalid interval.", details={"field": "checkin_interval_seconds"})
    response = error_response(exc, request_id="req-val")
    body = json.loads(response["body"])

    assert response["statusCode"] == 422
    assert body["error"]["details"] == {"field": "checkin_interval_seconds"}
