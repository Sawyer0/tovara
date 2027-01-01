"""Synchronous SQLite helpers for the SEP-3415 event service."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping
from typing import Any

from tovara_core.clock import Clock
from tovara_core.events.event_catalog import EVENT_NAMES
from tovara_core.storage import (
    EventsOutboxRepository,
    McpEventRecord,
    McpEventSubscriptionRecord,
    StoreConfigRepository,
    immediate_transaction,
)

_CURSOR_PATTERN = re.compile(r"^cur_(\d+)$")
_PENDING_BATCH_LIMIT = 200
_TURNKEY_EVENT_NAMES = frozenset(
    {"ig.sizing_inquiry_received", "drop.product_detected", "xray.alert_triggered"}
)


def enqueue_turnkey_dispatch_if_paid(
    conn: sqlite3.Connection,
    record: McpEventRecord,
    clock: Clock,
    payload: Mapping[str, Any],
) -> None:
    """Enqueue Turnkey work for paid stores within the caller's transaction."""
    if (
        StoreConfigRepository(conn).get().plan_tier == "paid_turnkey"
        and record.event_name in _TURNKEY_EVENT_NAMES
    ):
        EventsOutboxRepository(conn).enqueue_outbox_job(
            "turnkey_dispatch",
            {"event_name": record.event_name, "event_payload": dict(payload)},
            clock,
            dedupe_key=f"turnkey:{record.event_id}",
        )


def parse_event_cursor(cursor: str) -> int:
    """Parse a ``cur_<seq>`` cursor into a non-negative sequence integer."""
    match = _CURSOR_PATTERN.fullmatch(cursor)
    if match is None:
        raise ValueError(f"invalid event cursor: {cursor!r}")
    return int(match.group(1))


def tail_event_seq(conn: sqlite3.Connection) -> int:
    """Return the latest global event log sequence."""
    return EventsOutboxRepository(conn).get_event_tail_seq()


def create_subscription(
    conn: sqlite3.Connection,
    *,
    event_name: str,
    filter_arguments: Mapping[str, Any],
    callback_url: str,
    client_secret: str,
    expires_at_utc: str,
    clock: Clock,
    start_seq: int,
) -> McpEventSubscriptionRecord:
    """Create an active subscription and persist its initial cursor atomically."""
    repo = EventsOutboxRepository(conn)
    with immediate_transaction(conn):
        record = repo.create_event_subscription(
            event_name,
            filter_arguments,
            callback_url,
            client_secret,
            expires_at_utc,
            clock,
        )
        if start_seq > 0:
            repo.advance_subscription_cursor(record.subscription_id, start_seq)
            record = record.model_copy(update={"last_delivered_seq": start_seq})
    return record


def poll_event_records(
    conn: sqlite3.Connection, event_name: str, after_seq: int, limit: int
) -> list[McpEventRecord]:
    """Read events of one name in ascending sequence order."""
    return EventsOutboxRepository(conn).poll_mcp_events(event_name, after_seq, limit)


def deactivate_subscription(conn: sqlite3.Connection, subscription_id: str) -> bool:
    """Deactivate a subscription, returning whether it was active."""
    return EventsOutboxRepository(conn).deactivate_event_subscription(subscription_id)


def emit_event_sync(
    conn: sqlite3.Connection,
    clock: Clock,
    event_name: str,
    payload: Mapping[str, Any],
) -> McpEventRecord:
    """Atomically persist one event and enqueue matching subscription deliveries."""
    with immediate_transaction(conn):
        repo = EventsOutboxRepository(conn)
        record = repo.append_mcp_event(event_name, payload, clock)
        enqueue_turnkey_dispatch_if_paid(conn, record, clock, payload)
        for subscription in repo.list_active_event_subscriptions(event_name, clock.now_iso()):
            repo.enqueue_outbox_job(
                "deliver_mcp_webhook",
                {
                    "subscription_id": subscription.subscription_id,
                    "event_seq": record.seq,
                    "event_name": event_name,
                },
                clock,
                dedupe_key=f"webhook:{subscription.subscription_id}:{record.seq}",
            )
        return record


def enqueue_pending_subscription_deliveries(conn: sqlite3.Connection, clock: Clock) -> int:
    """Enqueue deliveries for active subscriptions lagging behind logged events."""
    repo = EventsOutboxRepository(conn)
    before = repo.count_active_outbox_jobs()
    now_iso = clock.now_iso()
    with immediate_transaction(conn):
        for event_name in EVENT_NAMES:
            for subscription in repo.list_active_event_subscriptions(event_name, now_iso):
                records = repo.poll_mcp_events(
                    subscription.event_name,
                    subscription.last_delivered_seq,
                    _PENDING_BATCH_LIMIT,
                )
                for record in records:
                    repo.enqueue_outbox_job(
                        "deliver_mcp_webhook",
                        {
                            "subscription_id": subscription.subscription_id,
                            "event_seq": record.seq,
                            "event_name": subscription.event_name,
                        },
                        clock,
                        dedupe_key=f"webhook:{subscription.subscription_id}:{record.seq}",
                    )
    return repo.count_active_outbox_jobs() - before
