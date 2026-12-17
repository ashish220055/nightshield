"""Injectable UTC clock abstraction for deterministic time handling."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    """Time provider protocol used by domain services and handlers."""

    def utc_now(self) -> datetime:
        """Return the current timezone-aware UTC datetime."""
        ...

    def utc_now_iso(self) -> str:
        """Return the current UTC timestamp formatted as ISO-8601 with trailing Z."""
        ...


def format_utc_iso(value: datetime) -> str:
    """Normalize a datetime to UTC ISO-8601 string with second precision."""
    if value.tzinfo is None:
        raise ValueError("Datetime must be timezone-aware")
    utc_value = value.astimezone(UTC).replace(microsecond=0)
    return utc_value.isoformat().replace("+00:00", "Z")


class SystemClock:
    """Production clock backed by the system UTC clock."""

    def utc_now(self) -> datetime:
        return datetime.now(tz=UTC)

    def utc_now_iso(self) -> str:
        return format_utc_iso(self.utc_now())


class FrozenClock:
    """Deterministic clock for unit, integration, and demo simulations."""

    def __init__(self, initial: datetime | None = None) -> None:
        base = initial if initial is not None else datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)
        if base.tzinfo is None:
            raise ValueError("Initial datetime must be timezone-aware")
        self._now = base.astimezone(UTC)

    def utc_now(self) -> datetime:
        return self._now

    def utc_now_iso(self) -> str:
        return format_utc_iso(self._now)

    def advance(self, seconds: int) -> datetime:
        """Advance simulated clock forward by the given number of seconds."""
        self._now = self._now + timedelta(seconds=seconds)
        return self._now

    def set_time(self, value: datetime) -> None:
        """Set simulated clock to an explicit timezone-aware datetime."""
        if value.tzinfo is None:
            raise ValueError("Datetime must be timezone-aware")
        self._now = value.astimezone(UTC)
