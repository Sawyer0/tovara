"""Synchronous outbox claim, completion, and retry helpers."""

from __future__ import annotations

import json
import random
import sqlite3
from collections.abc import Mapping
from typing import Any, cast

from tovara_core.clock import Clock
from tovara_core.storage import EventsOutboxRepository, OutboxJobRecord

HOLD_REFRESH_SECONDS = 15.0
RETRY_BASE_DELAY_SECONDS = 30.0
RETRY_MAX_DELAY_SECONDS = 3600.0
ERROR_MAX_LENGTH = 500


def compute_retry_delay_seconds(
    attempts: int,
    *,
    base_delay_seconds: float = RETRY_BASE_DELAY_SECONDS,
    max_delay_seconds: float = RETRY_MAX_DELAY_SECONDS,
) -> int:
    """Compute capped exponential backoff with uniform 0.5-1.0 jitter."""
    exponent = min(max(0, attempts - 1), 60)
    exponential = base_delay_seconds * (2.0**exponent)
    capped = min(max_delay_seconds, exponential)
    jittered = capped * random.uniform(0.5, 1.0)
    return max(1, round(jittered))


def claim_due_job(conn: sqlite3.Connection, clock: Clock) -> OutboxJobRecord | None:
    """Atomically claim one due outbox job."""
    return EventsOutboxRepository(conn).claim_due_outbox_job(clock)


def complete_job(conn: sqlite3.Connection, job_id: str) -> None:
    """Mark a running job completed."""
    EventsOutboxRepository(conn).complete_outbox_job(job_id)


def fail_job(
    conn: sqlite3.Connection,
    job_id: str,
    error: str,
    clock: Clock,
    *,
    attempts: int | None = None,
) -> None:
    """Record a failed attempt with exponential backoff and jitter."""
    repo = EventsOutboxRepository(conn)
    resolved_attempts = attempts
    if resolved_attempts is None:
        current = repo.get_outbox_job(job_id)
        resolved_attempts = current.attempts if current is not None else 1
    delay_seconds = compute_retry_delay_seconds(resolved_attempts)
    repo.fail_outbox_job(
        job_id,
        error,
        clock,
        retry_delay_seconds=delay_seconds,
    )


def count_active_jobs(conn: sqlite3.Connection) -> int:
    """Count pending plus running outbox rows."""
    return EventsOutboxRepository(conn).count_active_outbox_jobs()


def decode_job_payload(job: OutboxJobRecord) -> Mapping[str, Any]:
    """Decode a job's JSON object payload."""
    decoded: object = json.loads(job.payload_json)
    if not isinstance(decoded, Mapping):
        raise ValueError("outbox job payload must be a JSON object")
    return cast(Mapping[str, Any], decoded)
