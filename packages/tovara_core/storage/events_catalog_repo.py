"""SEP-3415 event log, webhook subscriptions, X-Ray runs, and audit log queries."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from tovara_core.clock import Clock
from tovara_core.storage._records import list_records, parse_record, required_record
from tovara_core.storage.models import (
    AuditLogRecord,
    McpEventRecord,
    McpEventSubscriptionRecord,
    XrayRunRecord,
)


class EventsCatalogMixin:
    """Event, subscription, X-Ray, and audit operations mixed into outbox repo."""

    _conn: sqlite3.Connection

    def append_mcp_event(
        self,
        event_name: str,
        payload: Mapping[str, Any],
        clock: Clock,
        *,
        event_id: str | None = None,
    ) -> McpEventRecord:
        row = self._conn.execute(
            """
            INSERT INTO mcp_events_log (event_id, event_name, payload_json, created_at_utc)
            VALUES (?, ?, ?, ?) RETURNING *
            """,
            (
                event_id if event_id is not None else f"evt_{uuid.uuid4().hex}",
                event_name,
                json.dumps(dict(payload), sort_keys=True),
                clock.now_iso(),
            ),
        ).fetchone()
        return required_record(McpEventRecord, row)

    def poll_mcp_events(self, event_name: str, after_seq: int, limit: int) -> list[McpEventRecord]:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        rows = self._conn.execute(
            """
            SELECT * FROM mcp_events_log
            WHERE event_name = ? AND seq > ?
            ORDER BY seq ASC LIMIT ?
            """,
            (event_name, after_seq, limit),
        ).fetchall()
        return list_records(McpEventRecord, rows)

    def get_event_tail_seq(self) -> int:
        row = self._conn.execute("SELECT COALESCE(MAX(seq), 0) FROM mcp_events_log").fetchone()
        return 0 if row is None else int(row[0])

    def create_event_subscription(
        self,
        event_name: str,
        filter_arguments: Mapping[str, Any],
        callback_url: str,
        client_secret: str,
        expires_at_utc: str,
        clock: Clock,
        *,
        subscription_id: str | None = None,
    ) -> McpEventSubscriptionRecord:
        row = self._conn.execute(
            """
            INSERT INTO mcp_event_subscriptions (
                subscription_id, event_name, filter_arguments_json, callback_url,
                client_secret, expires_at_utc, active, last_delivered_seq, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?) RETURNING *
            """,
            (
                subscription_id if subscription_id is not None else f"sub_{uuid.uuid4().hex}",
                event_name,
                json.dumps(dict(filter_arguments), sort_keys=True),
                callback_url,
                client_secret,
                expires_at_utc,
                clock.now_iso(),
            ),
        ).fetchone()
        return required_record(McpEventSubscriptionRecord, row)

    def get_event_subscription(self, subscription_id: str) -> McpEventSubscriptionRecord | None:
        row = self._conn.execute(
            "SELECT * FROM mcp_event_subscriptions WHERE subscription_id = ?",
            (subscription_id,),
        ).fetchone()
        return parse_record(McpEventSubscriptionRecord, row)

    def list_active_event_subscriptions(
        self, event_name: str, now_utc: str
    ) -> list[McpEventSubscriptionRecord]:
        rows = self._conn.execute(
            """
            SELECT * FROM mcp_event_subscriptions
            WHERE event_name = ? AND active = 1 AND expires_at_utc > ?
            ORDER BY created_at_utc, subscription_id
            """,
            (event_name, now_utc),
        ).fetchall()
        return list_records(McpEventSubscriptionRecord, rows)

    def advance_subscription_cursor(self, subscription_id: str, last_delivered_seq: int) -> None:
        self._conn.execute(
            """
            UPDATE mcp_event_subscriptions SET last_delivered_seq = ?
            WHERE subscription_id = ?
            """,
            (last_delivered_seq, subscription_id),
        )

    def deactivate_event_subscription(self, subscription_id: str) -> bool:
        cursor = self._conn.execute(
            """
            UPDATE mcp_event_subscriptions SET active = 0
            WHERE subscription_id = ? AND active = 1
            """,
            (subscription_id,),
        )
        return cursor.rowcount > 0

    def insert_xray_run(
        self,
        trigger_kind: Literal["manual", "scheduled_cron"],
        window_days: int,
        window_clamped_60d: bool,
        findings_json: str | Sequence[Mapping[str, Any]],
        clock: Clock,
        *,
        run_id: str | None = None,
    ) -> XrayRunRecord:
        if window_days < 1:
            raise ValueError("window_days must be >= 1")
        serialized = (
            findings_json
            if isinstance(findings_json, str)
            else json.dumps([dict(item) for item in findings_json], sort_keys=True)
        )
        row = self._conn.execute(
            """
            INSERT INTO xray_runs (
                run_id, trigger_kind, window_days, window_clamped_60d,
                findings_json, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?) RETURNING *
            """,
            (
                run_id if run_id is not None else f"xray_{uuid.uuid4().hex}",
                trigger_kind,
                window_days,
                1 if window_clamped_60d else 0,
                serialized,
                clock.now_iso(),
            ),
        ).fetchone()
        return required_record(XrayRunRecord, row)

    def get_latest_xray_run(self) -> XrayRunRecord | None:
        row = self._conn.execute(
            """
            SELECT * FROM xray_runs
            ORDER BY created_at_utc DESC, rowid DESC LIMIT 1
            """
        ).fetchone()
        return parse_record(XrayRunRecord, row)

    def list_xray_runs(self, limit: int = 10) -> list[XrayRunRecord]:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        rows = self._conn.execute(
            """
            SELECT * FROM xray_runs
            ORDER BY created_at_utc DESC, rowid DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return list_records(XrayRunRecord, rows)

    def append_audit_log(
        self,
        actor: str,
        action: str,
        outcome: str,
        clock: Clock,
        *,
        target_id: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        audit_id: str | None = None,
    ) -> AuditLogRecord:
        metadata_payload = {} if metadata is None else dict(metadata)
        row = self._conn.execute(
            """
            INSERT INTO audit_log (
                audit_id, actor, action, target_id, outcome, metadata_json, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING *
            """,
            (
                audit_id if audit_id is not None else f"aud_{uuid.uuid4().hex}",
                actor,
                action,
                target_id,
                outcome,
                json.dumps(metadata_payload, sort_keys=True),
                clock.now_iso(),
            ),
        ).fetchone()
        return required_record(AuditLogRecord, row)

    def list_audit_logs(self, limit: int = 50) -> list[AuditLogRecord]:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        rows = self._conn.execute(
            """
            SELECT * FROM audit_log
            ORDER BY created_at_utc DESC, rowid DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return list_records(AuditLogRecord, rows)
