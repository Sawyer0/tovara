"""72-hour gross-to-net cart attribution with idempotent refund clawback."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    AttributionRecord,
    ShopifyRepository,
    SizingInquiryRepository,
)


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def reconcile_order_attribution(
    conn: sqlite3.Connection, order_id: str, settings: TovaraSettings
) -> AttributionRecord | None:
    """Recompute gross, refund clawback, and net cents for one synced order."""
    shopify = ShopifyRepository(conn)
    inquiries = SizingInquiryRepository(conn)
    order = shopify.get_order(order_id)
    if order is None or not order.cart_agent_ref:
        return None
    inquiry = inquiries.get_inquiry_by_attribution_token(order.cart_agent_ref)
    if inquiry is None or inquiry.status != "replied" or inquiry.dispatched_at_utc is None:
        return None
    dispatched_at = _parse_utc(inquiry.dispatched_at_utc)
    order_created_at = _parse_utc(order.created_at_utc)
    window_end = dispatched_at + timedelta(hours=settings.attribution_window_hours)
    if order_created_at < dispatched_at or order_created_at > window_end:
        return None
    gross_cents = int(order.total_cents)
    refunds = shopify.list_refunds(order_id)
    refund_sum_cents = sum(int(refund.refund_amount_cents) for refund in refunds)
    clawback_cents = min(gross_cents, refund_sum_cents)
    net_cents = gross_cents - clawback_cents
    existing = inquiries.get_attribution(order.cart_agent_ref)
    attributed_at_utc = existing.attributed_at_utc if existing is not None else order.synced_at_utc
    record = AttributionRecord(
        attribution_token=order.cart_agent_ref,
        inquiry_id=inquiry.inquiry_id,
        order_id=order.order_id,
        gross_cents=gross_cents,
        clawback_cents=clawback_cents,
        net_cents=net_cents,
        attributed_at_utc=attributed_at_utc,
        updated_at_utc=order.synced_at_utc,
    )
    return inquiries.upsert_attribution(record)
