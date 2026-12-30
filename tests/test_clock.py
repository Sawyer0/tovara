"""Clock tests."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from tests.clock import ManualClock
from tovara_core.clock import Clock, UtcClock

_ISO_UTC_MILLISECONDS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")


def test_utc_clock_returns_aware_utc_and_iso_milliseconds() -> None:
    clock: Clock = UtcClock()
    now = clock.now_utc()
    assert now.tzinfo is not None
    assert now.utcoffset() == UTC.utcoffset(now)
    assert _ISO_UTC_MILLISECONDS.match(clock.now_iso()) is not None


def test_manual_clock_advances_deterministically() -> None:
    clock = ManualClock(datetime(2026, 2, 3, 4, 5, 6, tzinfo=UTC))
    assert clock.now_iso() == "2026-02-03T04:05:06.000Z"
    clock.advance(90.25)
    assert clock.now_iso() == "2026-02-03T04:06:36.250Z"
    parsed = datetime.fromisoformat(clock.now_iso().replace("Z", "+00:00"))
    assert parsed == clock.now_utc()
