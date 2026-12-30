"""Dead-man timeout scheduling and atomic failover transitions."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from tovara_core.clock import Clock, format_utc
from tovara_core.events.sep3415_store import emit_event_sync
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    EventsOutboxRepository,
    InquiryStateConflictError,
    OutboxJobRecord,
    SizingInquiryRepository,
    StoreConfigRepository,
    immediate_transaction,
)

_DEADMAN_PLAN_TIERS = frozenset({"free_byo_ai", "paid_high_volume"})


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def schedule_deadman_if_eligible(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    inquiry_id: str,
) -> OutboxJobRecord | None:
    """Schedule the 180s dead-man check for BYO-AI/high-volume plan tiers."""
    store = StoreConfigRepository(conn).get()
    if store.plan_tier not in _DEADMAN_PLAN_TIERS:
        return None
    inquiry = SizingInquiryRepository(conn).get_inquiry(inquiry_id)
    if inquiry is None or inquiry.status != "awaiting_agent":
        return None
    run_after_utc = format_utc(
        clock.now_utc() + timedelta(seconds=settings.agent_reply_sla_seconds)
    )
    return EventsOutboxRepository(conn).enqueue_outbox_job(
        "deadman_check",
        {"inquiry_id": inquiry_id},
        clock,
        dedupe_key=f"deadman:{inquiry_id}",
        run_after_utc=run_after_utc,
    )


def _should_emit_upgrade_alert(
    last_failover_alert_utc: str | None,
    settings: TovaraSettings,
    clock: Clock,
) -> bool:
    if last_failover_alert_utc is None:
        return True
    elapsed = (clock.now_utc() - _parse_utc(last_failover_alert_utc)).total_seconds()
    return elapsed >= settings.failover_alert_cooldown_seconds


def run_deadman_check(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    inquiry_id: str,
) -> bool:
    """Transition a still-waiting inquiry to unanswered_failover atomically."""
    inquiries = SizingInquiryRepository(conn)
    stores = StoreConfigRepository(conn)
    events = EventsOutboxRepository(conn)
    with immediate_transaction(conn):
        inquiry = inquiries.get_inquiry(inquiry_id)
        if inquiry is None or inquiry.status != "awaiting_agent":
            return False
        try:
            moved = inquiries.compare_and_set_inquiry_status(
                inquiry_id,
                "awaiting_agent",
                "unanswered_failover",
                "deadman_sla_exceeded",
            )
        except InquiryStateConflictError:
            return False
        store = stores.get()
        emit_event_sync(
            conn,
            clock,
            "billing.cap_or_failover_triggered",
            {
                "inquiry_id": moved.inquiry_id,
                "reason": "deadman_sla_exceeded",
                "session_epoch": moved.session_epoch,
                "received_at_utc": moved.received_at_utc,
            },
        )
        if _should_emit_upgrade_alert(store.last_failover_alert_utc, settings, clock):
            stores.update_fields({"last_failover_alert_utc": clock.now_iso()}, clock)
            events.enqueue_outbox_job(
                "deliver_mcp_webhook",
                {
                    "event_name": "billing.cap_or_failover_triggered",
                    "inquiry_id": inquiry_id,
                    "alert_kind": "founder_upgrade",
                },
                clock,
                dedupe_key=f"failover_upgrade_alert:{inquiry_id}",
            )
        events.append_audit_log(
            actor="system",
            action="deadman_failover",
            outcome="unanswered_failover",
            clock=clock,
            target_id=inquiry_id,
            metadata={
                "reason": "deadman_sla_exceeded",
                "plan_tier": store.plan_tier,
                "session_epoch": moved.session_epoch,
                "received_at_utc": moved.received_at_utc,
            },
        )
        return True
