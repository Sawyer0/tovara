"""Provenance envelope and UTC time parsing for deterministic X-Ray checks."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class ProvenanceEnvelope(BaseModel):
    """Provenance-guarded result emitted by each X-Ray check."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    check_id: str
    confidence: Literal["verified", "lower_bound", "insufficient_sample"]
    data_basis_flags: list[str]
    sample_size: int
    sample_floor: int
    estimated_leak_cents: int | None
    headline: str
    evidence: list[dict[str, Any]]


def parse_utc(value: str) -> datetime:
    """Parse an ISO-8601 timestamp into a timezone-aware UTC datetime."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def age_days(value: str, now: datetime) -> float:
    """Return the age of an ISO-8601 timestamp relative to now, in days."""
    return (now - parse_utc(value)).total_seconds() / 86400.0
