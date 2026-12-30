"""Deterministic UTC clock protocols and implementations."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol


def format_utc(value: datetime) -> str:
    """Format a datetime as a millisecond-precision ISO-8601 UTC string."""
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Clock(Protocol):
    """Source of current UTC time."""

    def now_utc(self) -> datetime:
        """Return the current timezone-aware UTC datetime."""
        ...

    def now_iso(self) -> str:
        """Return the current time as an ISO-8601 UTC string ending in Z."""
        ...


class UtcClock:
    """Read the operating system UTC clock."""

    def now_utc(self) -> datetime:
        """Return the current timezone-aware UTC datetime."""
        return datetime.now(UTC)

    def now_iso(self) -> str:
        """Return the current time formatted as ISO-8601 UTC."""
        return format_utc(self.now_utc())
