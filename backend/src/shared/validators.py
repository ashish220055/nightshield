"""Shared input validators for phone numbers, emails, and IANA timezones."""

from __future__ import annotations

import re
from zoneinfo import available_timezones

E164_PATTERN = re.compile(r"^\+[1-9]\d{6,14}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
OTP_PATTERN = re.compile(r"^\d{6}$")


def validate_e164_phone(value: str) -> str:
    """Validate and normalize an E.164 phone number."""
    normalized = value.strip()
    if not E164_PATTERN.match(normalized):
        raise ValueError("Phone number must be in E.164 format (e.g. +919876543210).")
    return normalized


def validate_email_address(value: str) -> str:
    """Validate and normalize an email address."""
    normalized = value.strip().lower()
    if len(normalized) > 254 or not EMAIL_PATTERN.match(normalized):
        raise ValueError("Invalid email address format.")
    return normalized


def validate_iana_timezone(value: str) -> str:
    """Validate that a timezone string is a known IANA timezone."""
    normalized = value.strip()
    if not normalized or normalized not in available_timezones():
        raise ValueError("Timezone must be a valid IANA timezone (e.g. Asia/Kolkata).")
    return normalized
