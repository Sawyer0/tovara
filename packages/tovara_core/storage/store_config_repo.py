"""Singleton store_config repository with kill-switch epoch semantics."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping

from tovara_core.clock import Clock
from tovara_core.storage.connection import immediate_transaction
from tovara_core.storage.events_outbox_repo import EventsOutboxRepository
from tovara_core.storage.models import StoreConfigRecord

_MUTABLE_COLUMNS: frozenset[str] = frozenset(
    {
        "shop_domain",
        "ig_user_id",
        "plan_tier",
        "monthly_reply_cap",
        "replies_used_this_period",
        "billing_period_start_utc",
        "outbound_paused",
        "pause_reason",
        "two_way_ship_cost_cents",
        "promised_ship_days",
        "founder_email",
        "slack_channel_id",
        "webhook_ingress_token_hash",
        "mcp_bearer_token_hash",
        "admin_session_secret_hash",
        "bootstrap_claimed",
        "connector_ids_json",
        "session_epoch",
        "last_failover_alert_utc",
        "updated_at_utc",
    }
)


def _record(row: sqlite3.Row | None) -> StoreConfigRecord:
    if row is None:
        raise LookupError("store_config singleton row id=1 is missing")
    return StoreConfigRecord.model_validate(dict(row))


class StoreConfigRepository:
    """Read and update the single-tenant store_config row (id = 1)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get(self) -> StoreConfigRecord:
        row = self._conn.execute("SELECT * FROM store_config WHERE id = 1").fetchone()
        return _record(row)

    def update_fields(
        self, updates: Mapping[str, str | int | None], clock: Clock
    ) -> StoreConfigRecord:
        if not updates:
            raise ValueError("updates must contain at least one store_config column")
        unknown = sorted(set(updates) - _MUTABLE_COLUMNS)
        if unknown:
            raise ValueError(f"unknown store_config columns: {', '.join(unknown)}")
        merged: dict[str, str | int | None] = dict(updates)
        merged["updated_at_utc"] = clock.now_iso()
        assignments = ", ".join(f"{column} = ?" for column in merged)
        row = self._conn.execute(
            f"UPDATE store_config SET {assignments} WHERE id = 1 RETURNING *",
            tuple(merged.values()),
        ).fetchone()
        return _record(row)

    def claim_bootstrap_admin(
        self, admin_session_secret_hash: str, clock: Clock
    ) -> StoreConfigRecord | None:
        """Atomically claim the one-time bootstrap admin session secret."""
        now = clock.now_iso()
        with immediate_transaction(self._conn):
            row = self._conn.execute(
                """
                UPDATE store_config
                SET admin_session_secret_hash = ?, bootstrap_claimed = 1, updated_at_utc = ?
                WHERE id = 1 AND bootstrap_claimed = 0
                RETURNING *
                """,
                (admin_session_secret_hash, now),
            ).fetchone()
            if row is None:
                return None
            EventsOutboxRepository(self._conn).append_audit_log(
                "bootstrap",
                "claim_bootstrap_admin",
                "claimed",
                clock,
                target_id="store_config",
            )
        return _record(row)

    def set_outbound_pause(
        self, paused: bool, reason: str | None, clock: Clock
    ) -> StoreConfigRecord:
        now = clock.now_iso()
        with immediate_transaction(self._conn):
            if paused:
                row = self._conn.execute(
                    """
                    UPDATE store_config
                    SET outbound_paused = 1, pause_reason = ?,
                        session_epoch = session_epoch + 1, updated_at_utc = ?
                    WHERE id = 1 RETURNING *
                    """,
                    (reason, now),
                ).fetchone()
            else:
                row = self._conn.execute(
                    """
                    UPDATE store_config
                    SET outbound_paused = 0, pause_reason = NULL, updated_at_utc = ?
                    WHERE id = 1 RETURNING *
                    """,
                    (now,),
                ).fetchone()
        return _record(row)
