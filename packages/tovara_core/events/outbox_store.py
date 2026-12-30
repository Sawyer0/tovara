"""Synchronous outbox claim, completion, and retry helpers."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from typing import Any, cast

from tovara_core.clock import Clock
from tovara_core.storage import EventsOutboxRepository, OutboxJobRecord

HOLD_REFRESH_SECONDS = 15.0
RETRY_DELAY_SECONDS = 30
ERROR_MAX_LENGTH = 500


def claim_due_job(conn: sqlite3.Connection, clock: Clock) -> OutboxJobRecord | None:
    """Atomically claim one due outbox job."""
    return EventsOutboxRepository(conn).claim_due_outbox_job(clock)


def complete_job(conn: sqlite3.Connection, job_id: str) -> None:
    """Mark a running job completed."""
    EventsOutboxRepository(conn).complete_outbox_job(job_id)


def fail_job(conn: sqlite3.Connection, job_id: str, error: str, clock: Clock) -> None:
    """Record a failed attempt, scheduling a retry or dead-lettering."""
    EventsOutboxRepository(conn).fail_outbox_job(
        job_id,
        error,
        clock,
        retry_delay_seconds=RETRY_DELAY_SECONDS,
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
