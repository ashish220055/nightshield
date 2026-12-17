"""Unit tests for SystemClock and FrozenClock."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.shared.clock import FrozenClock, SystemClock, format_utc_iso


def test_frozen_clock_advances_deterministically() -> None:
    clock = FrozenClock(datetime(2026, 12, 17, 18, 0, 0, tzinfo=UTC))
    assert clock.utc_now_iso() == "2026-12-17T18:00:00Z"

    clock.advance(90)
    assert clock.utc_now_iso() == "2026-12-17T18:01:30Z"


def test_format_utc_iso_rejects_naive_datetime() -> None:
    naive = datetime(2026, 12, 17, 18, 0, 0)
    with pytest.raises(ValueError, match="timezone-aware"):
        format_utc_iso(naive)


def test_system_clock_returns_utc_iso() -> None:
    clock = SystemClock()
    now = clock.utc_now()
    assert now.tzinfo == UTC
    assert clock.utc_now_iso().endswith("Z")
