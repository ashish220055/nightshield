"""Unit tests for structured logging and sensitive-field redaction."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from src.shared.clock import FrozenClock
from src.shared.logging import REDACTED_VALUE, StructuredJsonFormatter, redact_data


def test_redact_data_scrubs_nested_pii_and_tokens() -> None:
    payload = {
        "request_id": "req-123",
        "journey_id": "jrn-456",
        "phone_e164": "+919876543210",
        "email": "traveller@example.com",
        "share_token": "raw-secret-token",
        "nested": {
            "latitude": 12.9716,
            "longitude": 77.5946,
            "status": "ACTIVE",
        },
        "contacts": [{"phone": "+911234567890", "name": "Asha"}],
    }

    sanitized = redact_data(payload)

    assert sanitized["request_id"] == "req-123"
    assert sanitized["journey_id"] == "jrn-456"
    assert sanitized["phone_e164"] == REDACTED_VALUE
    assert sanitized["email"] == REDACTED_VALUE
    assert sanitized["share_token"] == REDACTED_VALUE
    assert sanitized["nested"]["latitude"] == REDACTED_VALUE
    assert sanitized["nested"]["longitude"] == REDACTED_VALUE
    assert sanitized["nested"]["status"] == "ACTIVE"
    assert sanitized["contacts"][0]["phone"] == REDACTED_VALUE
    assert sanitized["contacts"][0]["name"] == "Asha"


def test_json_formatter_outputs_single_line_json_with_redaction() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    formatter = StructuredJsonFormatter(service_name="nightshield-api", clock=clock)
    record = logging.LogRecord(
        name="nightshield.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="share.created",
        args=(),
        exc_info=None,
    )
    record.context = {"journey_id": "jrn-1", "token": "secret-abc"}

    rendered = formatter.format(record)
    parsed = json.loads(rendered)

    assert parsed["timestamp"] == "2026-12-17T18:00:00Z"
    assert parsed["context"]["journey_id"] == "jrn-1"
    assert parsed["context"]["token"] == REDACTED_VALUE
    assert "secret-abc" not in rendered
