"""Unit tests for CloudWatch EMF metrics emission and log PII/token redaction."""

from __future__ import annotations

import io
import json
import logging
from datetime import UTC, datetime

from src.shared.clock import FrozenClock
from src.shared.logging import StructuredJsonFormatter, redact_text
from src.shared.metrics import emit_metric


def test_emit_metric_produces_valid_cloudwatch_emf_without_pii() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 22, 0, 0, tzinfo=UTC))
    stream = io.StringIO()
    logger = logging.getLogger("nightshield.metrics.test")
    logger.handlers.clear()
    logger.propagate = False
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    emitted = emit_metric(
        "SosTriggered",
        value=1,
        unit="Count",
        environment="dev",
        service_name="nightshield-api-dev",
        clock=clock,
        metrics_logger=logger,
    )
    parsed = json.loads(stream.getvalue().strip())
    assert parsed == emitted
    assert parsed["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "NightShield/dev"
    assert parsed["_aws"]["CloudWatchMetrics"][0]["Dimensions"] == [["Environment"]]
    assert parsed["Environment"] == "dev"
    assert parsed["SosTriggered"] == 1


def test_log_redaction_scrubs_bearer_share_urls_emails_and_sensitive_keys() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 22, 0, 0, tzinfo=UTC))
    formatter = StructuredJsonFormatter("nightshield-api", clock=clock)

    scrubbed = redact_text(
        "Error with Bearer eyJhbGciOi.abc.def calling /share/supersecrettoken12345 "
        "for user@example.com"
    )
    assert "eyJhbGciOi" not in scrubbed
    assert "supersecrettoken12345" not in scrubbed
    assert "user@example.com" not in scrubbed
    assert "Bearer [REDACTED]" in scrubbed
    assert "/share/[REDACTED]" in scrubbed
    assert "[REDACTED_EMAIL]" in scrubbed

    try:
        raise RuntimeError("Failed with Bearer secret-jwt-token and /share/opaque_share_123456")
    except RuntimeError as exc:
        record = logging.LogRecord(
            name="test.logger",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="request failed for %s",
            args=("asha@example.com",),
            exc_info=(type(exc), exc, exc.__traceback__),
        )
        record.context = {
            "request_id": "req-123",
            "journey_id": "jrn-123",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "note": "Private safety note",
            "reason": "False alarm private note",
            "token": "raw-token-value",
        }
        line = formatter.format(record)
        data = json.loads(line)
        assert data["context"]["request_id"] == "req-123"
        assert data["context"]["journey_id"] == "jrn-123"
        assert data["context"]["latitude"] == "[REDACTED]"
        assert data["context"]["longitude"] == "[REDACTED]"
        assert data["context"]["note"] == "[REDACTED]"
        assert data["context"]["reason"] == "[REDACTED]"
        assert data["context"]["token"] == "[REDACTED]"
        assert "asha@example.com" not in line
        assert "secret-jwt-token" not in line
        assert "opaque_share_123456" not in line
