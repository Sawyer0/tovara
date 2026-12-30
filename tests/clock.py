"""Deterministic controllable clock for tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tovara_core.clock import format_utc


class ManualClock:
    """A UTC clock that tests can advance without sleeping."""

    def __init__(self, initial_utc: datetime | None = None) -> None:
        start = initial_utc if initial_utc is not None else datetime(2026, 1, 1, tzinfo=UTC)
        if start.tzinfo is None:
            start = start.replace(tzinfo=UTC)
        self._current = start.astimezone(UTC)

    def now_utc(self) -> datetime:
        return self._current

    def now_iso(self) -> str:
        return format_utc(self._current)

    def advance(self, seconds: float) -> None:
        self._current += timedelta(seconds=seconds)

    def set(self, value: datetime) -> None:
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        self._current = value.astimezone(UTC)
