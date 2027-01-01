"""Durable X-Ray job creation and delivery for the Klaviyo destination."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Mapping
from typing import Any

from tovara_core.clock import Clock
from tovara_core.gateway.klaviyo_adapter import KlaviyoGatewayAdapter
from tovara_core.settings import TovaraSettings
from tovara_core.settings_connectors import has_connector_binding
from tovara_core.storage import (
    EventsOutboxRepository,
    ShopifyRepository,
    immediate_transaction,
)
from tovara_core.xray.models import ProvenanceEnvelope


def _enqueue_if_new(
    conn: sqlite3.Connection,
    outbox: EventsOutboxRepository,
    payload: Mapping[str, Any],
    clock: Clock,
    dedupe_key: str,
) -> int:
    existing = conn.execute(
        "SELECT 1 FROM outbox_jobs "
        "WHERE dedupe_key = ? AND status IN ('pending', 'running') LIMIT 1",
        (dedupe_key,),
    ).fetchone()
    outbox.enqueue_outbox_job("klaviyo_sync", payload, clock, dedupe_key=dedupe_key)
    return 0 if existing is not None else 1


def enqueue_klaviyo_xray_jobs(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    envelopes: list[ProvenanceEnvelope],
) -> int:
    """Enqueue configured Fake-VIP and delayed-order Klaviyo actions."""
    if not has_connector_binding(settings, "klaviyo"):
        return 0
    orders = ShopifyRepository(conn).list_orders()
    by_hash: dict[str, list[Any]] = {}
    by_id = {order.order_id: order for order in orders}
    for order in orders:
        if order.customer_hash:
            by_hash.setdefault(order.customer_hash, []).append(order)
    outbox = EventsOutboxRepository(conn)
    enqueued = 0
    for envelope in envelopes:
        if envelope.check_id == "bracketing_and_fake_vips":
            enqueued += _enqueue_fake_vips(conn, outbox, by_hash, clock, envelope.evidence)
        if envelope.check_id == "stalled_chargeback_exposure":
            enqueued += _enqueue_stalled(conn, outbox, by_id, clock, envelope.evidence)
    return enqueued


def _enqueue_fake_vips(
    conn: sqlite3.Connection,
    outbox: EventsOutboxRepository,
    by_hash: dict[str, list[Any]],
    clock: Clock,
    evidence: list[dict[str, Any]],
) -> int:
    count = 0
    for entry in evidence:
        if entry.get("kind") != "fake_vip":
            continue
        customer_hash = entry.get("customer_hash")
        matching = by_hash.get(customer_hash, []) if isinstance(customer_hash, str) else []
        customer_id = next(
            (order.customer_external_id for order in matching if order.customer_external_id),
            customer_hash,
        )
        if not isinstance(customer_id, str) or not customer_id:
            continue
        window_date = max((order.created_at_utc[:10] for order in matching), default="unknown")
        dedupe = f"klaviyo:fake_vip:{customer_id}:{window_date}"
        payload = {
            "action": "suppress_fake_vip",
            "external_id": customer_id,
            "unique_id": dedupe,
            "window_date": window_date,
            "refund_rate": entry.get("refund_rate"),
            "orders_count": entry.get("orders_count"),
            "net_cents": entry.get("net_cents"),
        }
        count += _enqueue_if_new(conn, outbox, payload, clock, dedupe)
    return count


def _enqueue_stalled(
    conn: sqlite3.Connection,
    outbox: EventsOutboxRepository,
    by_id: dict[str, Any],
    clock: Clock,
    evidence: list[dict[str, Any]],
) -> int:
    count = 0
    for entry in evidence:
        order_id = entry.get("order_id")
        reason = entry.get("reason")
        if not isinstance(order_id, str) or not isinstance(reason, str):
            continue
        order = by_id.get(order_id)
        if order is None:
            continue
        external_id = order.customer_external_id or order.customer_hash
        if not external_id:
            continue
        dedupe = f"klaviyo:stalled:{order_id}:{reason}"
        payload = {
            "action": "shipping_delay_alert",
            "external_id": external_id,
            "order_id": order_id,
            "order_name": order.order_name,
            "reason": reason,
            "unique_id": dedupe,
            "age_days": entry.get("age_days"),
            "stall_days": entry.get("stall_days"),
            "promised_ship_days": entry.get("promised_ship_days"),
            "fulfillment_id": entry.get("fulfillment_id"),
            "last_scan_at_utc": entry.get("last_scan_at_utc"),
            "total_cents": entry.get("total_cents"),
        }
        count += _enqueue_if_new(conn, outbox, payload, clock, dedupe)
    return count


def _record_sync_audit(conn: sqlite3.Connection, action: str, target: str, clock: Clock) -> None:
    with immediate_transaction(conn):
        EventsOutboxRepository(conn).append_audit_log(
            actor="system",
            action="klaviyo_sync",
            outcome="completed",
            clock=clock,
            target_id=target,
            metadata={"destination_action": action},
        )


async def run_klaviyo_sync(
    *,
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    payload: Mapping[str, Any],
    adapter: KlaviyoGatewayAdapter,
) -> None:
    """Deliver one outbox job and record its result in the local audit log."""
    action = payload.get("action")
    external_id = payload.get("external_id")
    unique_id = payload.get("unique_id")
    if (
        not isinstance(action, str)
        or not isinstance(external_id, str)
        or not isinstance(unique_id, str)
    ):
        raise ValueError("klaviyo_sync payload requires action, external_id, and unique_id")
    occurred_at = clock.now_iso()
    value: float | None = None
    if action == "suppress_fake_vip":
        profile_props: dict[str, Any] = {
            "tovara_fake_vip": True,
            "tovara_suppress_vip_promos": True,
            "tovara_flagged_at_utc": occurred_at,
        }
        for src_key, dest_key in (
            ("refund_rate", "tovara_refund_rate"),
            ("orders_count", "tovara_orders_count"),
            ("net_cents", "tovara_net_cents"),
        ):
            if payload.get(src_key) is not None:
                profile_props[dest_key] = payload[src_key]
        profile_id = await adapter.upsert_profile(
            external_id=external_id,
            properties=profile_props,
        )
        list_id = settings.klaviyo_fake_vip_list_id
        if list_id and profile_id:
            await adapter.add_profile_to_list(list_id=list_id, profile_id=profile_id)
        properties: dict[str, Any] = {"window_date": payload.get("window_date")}
        for key in ("refund_rate", "orders_count", "net_cents"):
            if payload.get(key) is not None:
                properties[key] = payload[key]
        metric = "Tovara Fake VIP Flagged"
    elif action == "shipping_delay_alert":
        properties = {
            key: payload[key]
            for key in (
                "order_id",
                "order_name",
                "reason",
                "age_days",
                "stall_days",
                "promised_ship_days",
                "fulfillment_id",
                "last_scan_at_utc",
                "total_cents",
            )
            if payload.get(key) is not None
        }
        raw_total = payload.get("total_cents")
        if isinstance(raw_total, int) and not isinstance(raw_total, bool):
            value = round(raw_total / 100.0, 2)
        metric = "Tovara Shipping Delay Alert"
    else:
        raise ValueError(f"unsupported klaviyo_sync action: {action!r}")
    await adapter.track_event(
        metric_name=metric,
        external_id=external_id,
        unique_id=unique_id,
        occurred_at_utc=occurred_at,
        properties=properties,
        value=value,
    )
    await asyncio.to_thread(_record_sync_audit, conn, action, unique_id, clock)
