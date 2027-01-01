"""Bad-fit high-refund SKU X-Ray check."""

from __future__ import annotations

import sqlite3
from typing import Any

from tovara_core.clock import Clock
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    ReturnReasonRepository,
    ShopifyOrderItemRecord,
    ShopifyRepository,
)
from tovara_core.xray.models import ProvenanceEnvelope

CHECK_ID = "bad_fit_high_refund_skus"


def _split_integer(total: int, weights: list[int]) -> list[int]:
    weight_total = sum(weights)
    if weight_total <= 0:
        return [0] * len(weights)
    shares = [total * weight // weight_total for weight in weights]
    remainder = total - sum(shares)
    for index in range(remainder):
        shares[index % len(shares)] += 1
    return shares


def _fulfilled_order_ids(shopify: ShopifyRepository) -> set[str]:
    fulfillment_order_ids = {item.order_id for item in shopify.list_fulfillments()}
    result: set[str] = set()
    for order in shopify.list_orders():
        status = order.fulfillment_status
        if (status is not None and status not in ("", "unfulfilled")) or (
            order.order_id in fulfillment_order_ids
        ):
            result.add(order.order_id)
    return result


def _attribute_refunds(
    shopify: ShopifyRepository,
    fulfilled_order_ids: set[str],
    item_by_id: dict[str, ShopifyOrderItemRecord],
    order_items: dict[str, list[ShopifyOrderItemRecord]],
) -> tuple[dict[str, int], dict[str, int]]:
    refunded_units: dict[str, int] = {}
    refund_amount: dict[str, int] = {}
    for refund in shopify.list_refunds():
        if refund.order_id not in fulfilled_order_ids:
            continue
        shares: list[tuple[str, int, int]] = []
        if refund.line_item_id is not None:
            item = item_by_id.get(refund.line_item_id)
            if item is not None and item.product_id is not None:
                shares.append((item.product_id, refund.quantity, refund.refund_amount_cents))
        else:
            product_units: dict[str, int] = {}
            for order_item in order_items.get(refund.order_id, []):
                if order_item.product_id is not None:
                    product_id = order_item.product_id
                    product_units[product_id] = (
                        product_units.get(product_id, 0) + order_item.quantity
                    )
            product_ids = sorted(product_units)
            weights = [product_units[product_id] for product_id in product_ids]
            qty_shares = _split_integer(refund.quantity, weights)
            amount_shares = _split_integer(refund.refund_amount_cents, weights)
            shares.extend(
                (product_id, qty_share, amount_share)
                for product_id, qty_share, amount_share in zip(
                    product_ids, qty_shares, amount_shares, strict=True
                )
            )
        for product_id, qty_share, amount_share in shares:
            refunded_units[product_id] = refunded_units.get(product_id, 0) + qty_share
            refund_amount[product_id] = refund_amount.get(product_id, 0) + amount_share
    return refunded_units, refund_amount


def evaluate_bad_fit_skus(
    conn: sqlite3.Connection, settings: TovaraSettings, clock: Clock
) -> ProvenanceEnvelope:
    """Flag fulfilled SKUs whose unit refund rate exceeds the store baseline."""
    del clock
    shopify = ShopifyRepository(conn)
    fulfilled_order_ids = _fulfilled_order_ids(shopify)
    items = shopify.list_order_items()
    item_by_id = {item.line_item_id: item for item in items}
    order_items: dict[str, list[ShopifyOrderItemRecord]] = {}
    for item in items:
        order_items.setdefault(item.order_id, []).append(item)

    fulfilled_units: dict[str, int] = {}
    gross_value: dict[str, int] = {}
    for item in items:
        if item.order_id not in fulfilled_order_ids or item.product_id is None:
            continue
        product_id = item.product_id
        fulfilled_units[product_id] = fulfilled_units.get(product_id, 0) + item.quantity
        gross_value[product_id] = (
            gross_value.get(product_id, 0) + item.quantity * item.unit_price_cents
        )

    refunded_units, refund_amount = _attribute_refunds(
        shopify, fulfilled_order_ids, item_by_id, order_items
    )
    reason_counts: dict[str, dict[str, int]] = {}
    for reason in ReturnReasonRepository(conn).list_return_reasons():
        if reason.product_id is None:
            continue
        counts = reason_counts.setdefault(reason.product_id, {})
        counts[reason.fit_category] = counts.get(reason.fit_category, 0) + reason.quantity
    total_fulfilled = sum(fulfilled_units.values())
    total_refunded = sum(refunded_units.values())
    baseline_rate = total_refunded / total_fulfilled if total_fulfilled > 0 else 0.0
    evidence: list[dict[str, Any]] = []
    qualifying_loss = 0
    has_qualifying = False
    for product_id in sorted(fulfilled_units):
        units = fulfilled_units[product_id]
        refunded = refunded_units.get(product_id, 0)
        unit_rate = refunded / units
        below_floor = units < settings.bad_fit_min_units
        threshold = settings.bad_fit_multiplier * baseline_rate
        qualifies = not below_floor and baseline_rate > 0 and unit_rate >= threshold - 1e-12
        amount = refund_amount.get(product_id, 0)
        gross = gross_value.get(product_id, 0)
        fit_breakdown = reason_counts.get(product_id, {})
        dominant_reason = (
            min(fit_breakdown, key=lambda category: (-fit_breakdown[category], category))
            if fit_breakdown
            else None
        )
        evidence.append(
            {
                "product_id": product_id,
                "fulfilled_units": units,
                "refunded_units": refunded,
                "unit_refund_rate": unit_rate,
                "baseline_rate": baseline_rate,
                "refund_amount_cents": amount,
                "gross_item_value_cents": gross,
                "below_floor": below_floor,
                "qualifies": qualifies,
                "fit_reason_breakdown": fit_breakdown,
                "dominant_fit_reason": dominant_reason,
                "structured_returns_count": sum(fit_breakdown.values()),
            }
        )
        if qualifies:
            has_qualifying = True
            qualifying_loss += min(amount, gross)

    if not has_qualifying:
        return ProvenanceEnvelope(
            check_id=CHECK_ID,
            confidence="insufficient_sample",
            data_basis_flags=[],
            sample_size=total_fulfilled,
            sample_floor=settings.bad_fit_min_units,
            estimated_leak_cents=None,
            headline="No SKU clears the bad-fit sample floor and store refund baseline",
            evidence=evidence,
        )
    has_structured_reasons = any(
        entry["qualifies"] and entry["structured_returns_count"] > 0 for entry in evidence
    )
    return ProvenanceEnvelope(
        check_id=CHECK_ID,
        confidence="verified",
        data_basis_flags=["structured_return_reasons"] if has_structured_reasons else [],
        sample_size=total_fulfilled,
        sample_floor=settings.bad_fit_min_units,
        estimated_leak_cents=qualifying_loss,
        headline="High-refund SKUs exceed the store baseline and sample floor",
        evidence=evidence,
    )
