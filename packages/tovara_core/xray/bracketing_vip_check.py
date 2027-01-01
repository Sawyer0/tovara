"""Multi-size bracketing and Fake-VIP X-Ray check."""

from __future__ import annotations

import sqlite3
from typing import Any

from tovara_core.clock import Clock
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    ReturnReasonRepository,
    ShopifyOrderItemRecord,
    ShopifyOrderRecord,
    ShopifyRefundRecord,
    ShopifyRepository,
    StoreConfigRepository,
)
from tovara_core.xray.models import ProvenanceEnvelope, age_days

CHECK_ID = "bracketing_and_fake_vips"


def _group_items_by_order(
    items: list[ShopifyOrderItemRecord],
) -> dict[str, list[ShopifyOrderItemRecord]]:
    grouped: dict[str, list[ShopifyOrderItemRecord]] = {}
    for item in items:
        grouped.setdefault(item.order_id, []).append(item)
    return grouped


def _group_refunds_by_order(
    refunds: list[ShopifyRefundRecord],
) -> dict[str, list[ShopifyRefundRecord]]:
    grouped: dict[str, list[ShopifyRefundRecord]] = {}
    for refund in refunds:
        grouped.setdefault(refund.order_id, []).append(refund)
    return grouped


def _bracketing_entries(
    eligible_orders: list[ShopifyOrderRecord],
    items_by_order: dict[str, list[ShopifyOrderItemRecord]],
    refunds_by_order: dict[str, list[ShopifyRefundRecord]],
    two_way_ship_cost_cents: int,
) -> tuple[list[dict[str, Any]], set[str]]:
    entries: list[dict[str, Any]] = []
    refund_ids: set[str] = set()
    for order in sorted(eligible_orders, key=lambda value: value.order_id):
        order_refunds = refunds_by_order.get(order.order_id, [])
        product_items: dict[str, list[ShopifyOrderItemRecord]] = {}
        for item in items_by_order.get(order.order_id, []):
            if item.product_id is not None:
                product_items.setdefault(item.product_id, []).append(item)
        for product_id in sorted(product_items):
            group = sorted(product_items[product_id], key=lambda value: value.line_item_id)
            sizes = sorted({item.size_label for item in group if item.size_label is not None})
            if len(sizes) < 2:
                continue
            line_ids = {item.line_item_id for item in group}
            matching_refunds = [
                refund
                for refund in order_refunds
                if refund.line_item_id is not None and refund.line_item_id in line_ids
            ]
            refunded_by_line: dict[str, int] = {}
            for refund in matching_refunds:
                line_id = refund.line_item_id
                if line_id is None:
                    continue
                refunded_by_line[line_id] = refunded_by_line.get(line_id, 0) + refund.quantity
            refunded_any = any(quantity > 0 for quantity in refunded_by_line.values())
            kept_any = any(
                item.quantity > refunded_by_line.get(item.line_item_id, 0) for item in group
            )
            if not refunded_any or not kept_any:
                continue
            refund_cents = sum(refund.refund_amount_cents for refund in matching_refunds)
            refund_ids.update(refund.refund_id for refund in matching_refunds)
            entries.append(
                {
                    "evidence_id": f"bracketing_order:{order.order_id}:{product_id}",
                    "kind": "bracketing_order",
                    "order_id": order.order_id,
                    "product_id": product_id,
                    "sizes": sizes,
                    "refund_cents": refund_cents,
                    "two_way_ship_cost_cents": two_way_ship_cost_cents,
                }
            )
    return entries, refund_ids


def _buyer_totals(
    eligible_orders: list[ShopifyOrderRecord],
    refunds_by_order: dict[str, list[ShopifyRefundRecord]],
) -> tuple[dict[str, list[str]], dict[str, int], dict[str, int], dict[str, set[str]]]:
    buyer_orders: dict[str, list[str]] = {}
    buyer_gross: dict[str, int] = {}
    for order in eligible_orders:
        customer_hash = order.customer_hash
        if customer_hash is None:
            continue
        buyer_orders.setdefault(customer_hash, []).append(order.order_id)
        buyer_gross[customer_hash] = buyer_gross.get(customer_hash, 0) + order.total_cents
    buyer_refunds: dict[str, int] = {}
    buyer_refund_ids: dict[str, set[str]] = {}
    for customer_hash, order_ids in buyer_orders.items():
        refunds = [
            refund for order_id in order_ids for refund in refunds_by_order.get(order_id, [])
        ]
        buyer_refunds[customer_hash] = sum(refund.refund_amount_cents for refund in refunds)
        buyer_refund_ids[customer_hash] = {refund.refund_id for refund in refunds}
    return buyer_orders, buyer_gross, buyer_refunds, buyer_refund_ids


def _fake_vip_entries(
    eligible_orders: list[ShopifyOrderRecord],
    refunds_by_order: dict[str, list[ShopifyRefundRecord]],
) -> tuple[list[dict[str, Any]], set[str]]:
    buyer_orders, buyer_gross, buyer_refunds, buyer_refund_ids = _buyer_totals(
        eligible_orders, refunds_by_order
    )
    pool = sorted(buyer for buyer, order_ids in buyer_orders.items() if len(order_ids) >= 2)
    if not pool:
        return [], set()
    ranked_gross = sorted(pool, key=lambda buyer: (-buyer_gross[buyer], buyer))
    top_gross_count = max(1, (len(pool) + 19) // 20)
    buyer_net = {buyer: buyer_gross[buyer] - buyer_refunds.get(buyer, 0) for buyer in pool}
    ranked_net = sorted(pool, key=lambda buyer: (-buyer_net[buyer], buyer))
    top_net_count = max(1, (len(pool) + 3) // 4)
    net_threshold = buyer_net[ranked_net[top_net_count - 1]]
    entries: list[dict[str, Any]] = []
    flagged_refund_ids: set[str] = set()
    for buyer in sorted(ranked_gross[:top_gross_count]):
        gross = buyer_gross[buyer]
        refunds = buyer_refunds.get(buyer, 0)
        net = gross - refunds
        refund_rate = refunds / gross if gross > 0 else 0.0
        high_refund = gross > 0 and refund_rate >= 0.5
        dropped_spend = net < net_threshold
        if not high_refund and not dropped_spend:
            continue
        flagged_refund_ids.update(buyer_refund_ids.get(buyer, set()))
        entries.append(
            {
                "evidence_id": f"fake_vip:{buyer}",
                "kind": "fake_vip",
                "customer_hash": buyer,
                "orders_count": len(buyer_orders[buyer]),
                "gross_cents": gross,
                "refund_cents": refunds,
                "net_cents": net,
                "refund_rate": refund_rate,
            }
        )
    return entries, flagged_refund_ids


def evaluate_bracketing_and_fake_vips(
    conn: sqlite3.Connection, settings: TovaraSettings, clock: Clock
) -> ProvenanceEnvelope:
    """Detect multi-size bracketing and high-refund Fake-VIP buyers on aged orders."""
    shopify = ShopifyRepository(conn)
    config = StoreConfigRepository(conn).get()
    now = clock.now_utc()
    min_order_age_days = float(settings.post_drop_age_days)
    eligible_orders = [
        order
        for order in shopify.list_orders()
        if age_days(order.created_at_utc, now) >= min_order_age_days
    ]
    sample_size = len(eligible_orders)
    if sample_size == 0:
        return ProvenanceEnvelope(
            check_id=CHECK_ID,
            confidence="insufficient_sample",
            data_basis_flags=[],
            sample_size=0,
            sample_floor=1,
            estimated_leak_cents=None,
            headline=(
                f"No orders aged at least {settings.post_drop_age_days} days "
                "available for bracketing analysis"
            ),
            evidence=[],
        )
    items_by_order = _group_items_by_order(shopify.list_order_items())
    refunds = shopify.list_refunds()
    refunds_by_order = _group_refunds_by_order(refunds)
    refunds_by_id = {refund.refund_id: refund for refund in refunds}
    bracketing, bracketing_refunds = _bracketing_entries(
        eligible_orders,
        items_by_order,
        refunds_by_order,
        config.two_way_ship_cost_cents,
    )
    return_reasons = ReturnReasonRepository(conn).list_return_reasons()
    reasons_by_order_product: dict[tuple[str, str], set[str]] = {}
    for reason in return_reasons:
        if reason.order_id is not None and reason.product_id is not None:
            reasons_by_order_product.setdefault((reason.order_id, reason.product_id), set()).add(
                reason.fit_category
            )
    for entry in bracketing:
        key = (str(entry["order_id"]), str(entry["product_id"]))
        fit_reasons = reasons_by_order_product.get(key)
        if fit_reasons:
            entry["fit_reasons"] = sorted(fit_reasons)
    vip_entries, vip_refunds = _fake_vip_entries(eligible_orders, refunds_by_order)
    evidence = bracketing + vip_entries
    evidence.sort(key=lambda entry: str(entry["evidence_id"]))
    leak_refund_ids = bracketing_refunds | vip_refunds
    estimated_leak = sum(
        refunds_by_id[refund_id].refund_amount_cents for refund_id in leak_refund_ids
    )
    return ProvenanceEnvelope(
        check_id=CHECK_ID,
        confidence="verified",
        data_basis_flags=[],
        sample_size=sample_size,
        sample_floor=1,
        estimated_leak_cents=estimated_leak,
        headline=f"{len(evidence)} bracketing or Fake-VIP findings across aged orders",
        evidence=evidence,
    )
