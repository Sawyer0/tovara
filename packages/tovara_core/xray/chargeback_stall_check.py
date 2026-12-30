"""Stalled chargeback exposure X-Ray check."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from tovara_core.clock import Clock
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    ShopifyFulfillmentRecord,
    ShopifyRepository,
    StoreConfigRepository,
)
from tovara_core.xray.models import ProvenanceEnvelope, age_days, parse_utc

CHECK_ID = "stalled_chargeback_exposure"


def _latest_recorded_iso(fulfillment: ShopifyFulfillmentRecord) -> str:
    candidates = [
        value
        for value in (
            fulfillment.last_scan_at_utc,
            fulfillment.in_transit_at_utc,
            fulfillment.created_at_utc,
        )
        if value is not None
    ]
    return max(candidates, key=parse_utc)


def _stalled_scan(
    fulfillments: list[ShopifyFulfillmentRecord],
    now: datetime,
    scan_stall_days: int,
) -> tuple[ShopifyFulfillmentRecord, str, float] | None:
    stalled: list[tuple[ShopifyFulfillmentRecord, str, float]] = []
    for fulfillment in fulfillments:
        if fulfillment.delivered_at_utc is not None:
            continue
        latest = _latest_recorded_iso(fulfillment)
        stall_days = age_days(latest, now)
        if stall_days > scan_stall_days:
            stalled.append((fulfillment, latest, stall_days))
    if not stalled:
        return None
    stalled.sort(key=lambda entry: (-entry[2], entry[0].fulfillment_id))
    return stalled[0]


def evaluate_stalled_chargeback_exposure(
    conn: sqlite3.Connection, settings: TovaraSettings, clock: Clock
) -> ProvenanceEnvelope:
    """Measure paid open orders exposed to chargebacks by shipping delays."""
    shopify = ShopifyRepository(conn)
    config = StoreConfigRepository(conn).get()
    promised_ship_days = config.promised_ship_days
    now = clock.now_utc()
    orders = [
        order
        for order in shopify.list_orders()
        if order.financial_status == "paid"
        and order.cancelled_at_utc is None
        and order.fulfillment_status != "fulfilled"
    ]
    sample_size = len(orders)
    if sample_size == 0:
        return ProvenanceEnvelope(
            check_id=CHECK_ID,
            confidence="insufficient_sample",
            data_basis_flags=[],
            sample_size=0,
            sample_floor=1,
            estimated_leak_cents=None,
            headline="No paid open unfulfilled orders available for chargeback exposure",
            evidence=[],
        )
    fulfillments_by_order: dict[str, list[ShopifyFulfillmentRecord]] = {}
    for fulfillment in shopify.list_fulfillments():
        fulfillments_by_order.setdefault(fulfillment.order_id, []).append(fulfillment)
    evidence: list[dict[str, Any]] = []
    exposure = 0
    for order in sorted(orders, key=lambda value: value.order_id):
        fulfillments = fulfillments_by_order.get(order.order_id, [])
        created_age = age_days(order.created_at_utc, now)
        if not fulfillments:
            if created_age > promised_ship_days:
                exposure += order.total_cents
                evidence.append(
                    {
                        "order_id": order.order_id,
                        "reason": "unshipped_overdue",
                        "age_days": created_age,
                        "total_cents": order.total_cents,
                        "promised_ship_days": promised_ship_days,
                        "created_at": order.created_at_utc,
                        "last_scan_at_utc": None,
                    }
                )
            continue
        stalled = _stalled_scan(fulfillments, now, settings.scan_stall_days)
        if stalled is None:
            continue
        fulfillment, latest, stall_days = stalled
        exposure += order.total_cents
        evidence.append(
            {
                "order_id": order.order_id,
                "reason": "scan_stalled",
                "stall_days": stall_days,
                "total_cents": order.total_cents,
                "promised_ship_days": promised_ship_days,
                "fulfillment_id": fulfillment.fulfillment_id,
                "created_at": order.created_at_utc,
                "last_scan_at_utc": latest,
            }
        )
    return ProvenanceEnvelope(
        check_id=CHECK_ID,
        confidence="verified",
        data_basis_flags=[],
        sample_size=sample_size,
        sample_floor=1,
        estimated_leak_cents=exposure,
        headline=f"{len(evidence)} paid open orders exposed to chargeback risk",
        evidence=evidence,
    )
