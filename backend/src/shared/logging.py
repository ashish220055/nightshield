"""Structured JSON logging with mandatory PII, token, and coordinate redaction."""

from __future__ import annotations

import json
import logging
from typing import Any

from src.shared.clock import Clock, SystemClock

REDACTED_VALUE = "[REDACTED]"

SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "authorization",
        "code",
        "email",
        "lat",
        "latitude",
        "lng",
        "lon",
        "longitude",
        "otp",
        "password",
        "phone",
        "phone_e164",
        "raw_token",
        "secret",
        "share_token",
        "share_url",
        "token",
    }
)


def redact_data(value: Any) -> Any:
    """Recursively redact sensitive fields from dictionaries and lists."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            normalized_key = str(key).strip().lower()
            if normalized_key in SENSITIVE_KEYS:
                sanitized[str(key)] = REDACTED_VALUE
            else:
                sanitized[str(key)] = redact_data(item)
        return sanitized
    if isinstance(value, list):
        return [redact_data(entry) for entry in value]
    return value


class StructuredJsonFormatter(logging.Formatter):
    """Format log records as single-line JSON with redacted structured context."""

    def __init__(self, service_name: str, clock: Clock | None = None) -> None:
        super().__init__()
        self._service_name = service_name
        self._clock = clock or SystemClock()

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self._clock.utc_now_iso(),
            "level": record.levelname,
            "service": self._service_name,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra_context = getattr(record, "context", None)
        if isinstance(extra_context, dict):
            payload["context"] = redact_data(extra_context)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def get_logger(
    name: str,
    *,
    service_name: str = "nightshield-api",
    level: str = "INFO",
    clock: Clock | None = None,
) -> logging.Logger:
    """Create or configure a structured JSON logger."""
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJsonFormatter(service_name=service_name, clock=clock))
        logger.addHandler(handler)
    return logger


def log_event(
    logger: logging.Logger,
    level: int,
    message: str,
    **context: Any,
) -> None:
    """Emit a structured log line with redacted extra context fields."""
    logger.log(level, message, extra={"context": context})
