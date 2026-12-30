"""Durable outbox job repository with atomic claim and retry semantics."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Mapping, Sequence
from datetime import timedelta
from typing import Any

from tovara_core.clock import Clock, format_utc
from tovara_core.storage.connection import immediate_transaction
from tovara_core.storage.models import OutboxJobKind, OutboxJobRecord


def _parse(row: sqlite3.Row | None) -> OutboxJobRecord | None:
    return None if row is None else OutboxJobRecord.model_validate(dict(row))


class EventsOutboxRepository:
    """Queue, claim, complete, and fail durable outbox jobs."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def enqueue_outbox_job(
        self,
        kind: OutboxJobKind,
        payload: Mapping[str, Any],
        clock: Clock,
        *,
        job_id: str | None = None,
        dedupe_key: str | None = None,
        run_after_utc: str | None = None,
        max_attempts: int = 4,
    ) -> OutboxJobRecord:
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        resolved_job_id = job_id if job_id is not None else f"job_{uuid.uuid4().hex}"
        now = clock.now_iso()
        payload_json = json.dumps(dict(payload), sort_keys=True)
        run_after = run_after_utc if run_after_utc is not None else now
        sql = """
            INSERT INTO outbox_jobs (
                job_id, kind, dedupe_key, payload_json, status, attempts,
                max_attempts, run_after_utc, last_error, created_at_utc
            ) VALUES (?, ?, ?, ?, 'pending', 0, ?, ?, NULL, ?)
        """
        params: tuple[object, ...] = (
            resolved_job_id,
            kind,
            dedupe_key,
            payload_json,
            max_attempts,
            run_after,
            now,
        )
        if dedupe_key is None:
            row = self._conn.execute(sql + " RETURNING *", params).fetchone()
            parsed = _parse(row)
            if parsed is None:
                raise RuntimeError("outbox job insert returned no row")
            return parsed
        row = self._conn.execute(
            sql + " ON CONFLICT(dedupe_key) DO NOTHING RETURNING *", params
        ).fetchone()
        if row is not None:
            parsed = _parse(row)
            if parsed is not None:
                return parsed
        existing = self._conn.execute(
            "SELECT * FROM outbox_jobs WHERE dedupe_key = ?", (dedupe_key,)
        ).fetchone()
        parsed_existing = _parse(existing)
        if parsed_existing is None:
            raise RuntimeError(f"dedupe_key {dedupe_key} vanished after conflict")
        return parsed_existing

    def claim_due_outbox_job(
        self, clock: Clock, *, kinds: Sequence[OutboxJobKind] | None = None
    ) -> OutboxJobRecord | None:
        if kinds is not None and len(kinds) == 0:
            return None
        sql = """
            UPDATE outbox_jobs
            SET status = 'running', attempts = attempts + 1
            WHERE job_id = (
                SELECT job_id FROM outbox_jobs
                WHERE status = 'pending' AND run_after_utc <= ?
        """
        params: list[object] = [clock.now_iso()]
        if kinds is not None:
            marks = ", ".join("?" for _ in kinds)
            sql += f" AND kind IN ({marks})"
            params.extend(kinds)
        sql += """
                ORDER BY run_after_utc, created_at_utc
                LIMIT 1
            )
            AND status = 'pending'
            RETURNING *
        """
        row = self._conn.execute(sql, params).fetchone()
        return _parse(row)

    def complete_outbox_job(self, job_id: str) -> OutboxJobRecord | None:
        row = self._conn.execute(
            """
            UPDATE outbox_jobs SET status = 'completed'
            WHERE job_id = ? AND status = 'running' RETURNING *
            """,
            (job_id,),
        ).fetchone()
        return _parse(row)

    def fail_outbox_job(
        self,
        job_id: str,
        error: str,
        clock: Clock,
        retry_delay_seconds: int = 30,
    ) -> OutboxJobRecord | None:
        with immediate_transaction(self._conn):
            row = self._conn.execute(
                "SELECT * FROM outbox_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                return None
            job = OutboxJobRecord.model_validate(dict(row))
            if job.status != "running":
                return None
            if job.attempts >= job.max_attempts:
                updated = self._conn.execute(
                    """
                    UPDATE outbox_jobs SET status = 'dead_letter', last_error = ?
                    WHERE job_id = ? AND status = 'running' RETURNING *
                    """,
                    (error, job_id),
                ).fetchone()
            else:
                retry_at = format_utc(clock.now_utc() + timedelta(seconds=retry_delay_seconds))
                updated = self._conn.execute(
                    """
                    UPDATE outbox_jobs
                    SET status = 'pending', last_error = ?, run_after_utc = ?
                    WHERE job_id = ? AND status = 'running' RETURNING *
                    """,
                    (error, retry_at, job_id),
                ).fetchone()
        return _parse(updated)

    def count_active_outbox_jobs(self) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM outbox_jobs WHERE status IN ('pending', 'running')"
        ).fetchone()
        if row is None:
            return 0
        return int(row[0])

    def get_outbox_job(self, job_id: str) -> OutboxJobRecord | None:
        row = self._conn.execute("SELECT * FROM outbox_jobs WHERE job_id = ?", (job_id,)).fetchone()
        return _parse(row)
