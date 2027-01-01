"""Persist authoritative Shopify fetch-back orders, items, and attribution."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Mapping
from typing import Any

from tovara_core.clock import Clock
from tovara_core.dispatch.attribution import reconcile_order_attribution
from tovara_core.events.shopify_field_parse import (
    as_mapping,
    extract_agent_ref,
    extract_order_total_cents,
    lower_str,
    optional_str,
    parse_money_cents,
    safe_int,
    size_label_from_variant,
)
from tovara_core.events.shopify_graphql import node_list
from tovara_core.events.shopify_order_children import (
    parse_order_fulfillments,
    parse_order_refunds,
)
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    ShopifyOrderItemRecord,
    ShopifyOrderRecord,
    ShopifyRepository,
    immediate_transaction,
)


def _customer_hash(order_obj: Mapping[str, Any]) -> str | None:
    direct = optional_str(order_obj.get("customer_hash"))
    if direct is not None:
        return direct
    customer = as_mapping(order_obj.get("customer"))
    if customer is None:
        return None
    customer_id = customer.get("id")
    if not isinstance(customer_id, str) or not customer_id:
        return None
    return hashlib.sha256(customer_id.encode("utf-8")).hexdigest()


def _customer_external_id(order_obj: Mapping[str, Any]) -> str | None:
    customer = as_mapping(order_obj.get("customer"))
    if customer is None:
        return None
    raw_id = optional_str(customer.get("id"))
    if raw_id is None:
        return None
    candidate = raw_id.rsplit("/", 1)[-1]
    return candidate if candidate.isdigit() else None


def _upsert_order_items(
    shopify: ShopifyRepository, order_id: str, order_obj: Mapping[str, Any]
) -> None:
    for index, node in enumerate(node_list(order_obj.get("lineItems"))):
        line_item_id = (
            optional_str(node.get("id"))
            or optional_str(node.get("line_item_id"))
            or f"{order_id}:line:{index}"
        )
        variant_mapping = as_mapping(node.get("variant"))
        variant_id = optional_str(node.get("variant_id")) or (
            optional_str(variant_mapping.get("id")) if variant_mapping else None
        )
        existing_variant = shopify.get_variant(variant_id) if variant_id is not None else None
        product_mapping = as_mapping(node.get("product"))
        product_id = optional_str(node.get("product_id"))
        if product_id is None and product_mapping is not None:
            product_id = optional_str(product_mapping.get("id"))
        if product_id is None and existing_variant is not None:
            product_id = existing_variant.product_id
        variant_title = variant_mapping.get("title") if variant_mapping else None
        size_label = existing_variant.size_label if existing_variant is not None else None
        if size_label is None:
            size_label = size_label_from_variant(
                variant_title or node.get("title"), node.get("sku")
            )
        price_raw = node.get("originalUnitPriceSet")
        if price_raw is None:
            price_raw = node.get("price", node.get("unit_price"))
        shopify.upsert_order_item(
            ShopifyOrderItemRecord(
                line_item_id=line_item_id,
                order_id=order_id,
                product_id=product_id,
                variant_id=variant_id,
                size_label=size_label,
                quantity=max(1, safe_int(node.get("quantity"), 1)),
                unit_price_cents=parse_money_cents(price_raw),
            )
        )


def apply_shopify_order(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    payload: Mapping[str, Any],
    order_obj: Mapping[str, Any],
) -> str:
    """Upsert one canonical Shopify order, its items, and attribution."""
    shopify = ShopifyRepository(conn)
    now_iso = clock.now_iso()
    order_id = (
        optional_str(order_obj.get("id"))
        or optional_str(payload.get("order_id"))
        or f"ord_{now_iso}"
    )
    cart_agent_ref = extract_agent_ref(order_obj)
    order = ShopifyOrderRecord(
        order_id=order_id,
        order_name=optional_str(order_obj.get("name")),
        customer_hash=_customer_hash(order_obj),
        customer_external_id=_customer_external_id(order_obj),
        financial_status=lower_str(
            order_obj.get("displayFinancialStatus", order_obj.get("financial_status"))
        ),
        fulfillment_status=lower_str(
            order_obj.get("displayFulfillmentStatus", order_obj.get("fulfillment_status"))
        ),
        total_cents=extract_order_total_cents(order_obj),
        cart_agent_ref=cart_agent_ref,
        cancelled_at_utc=optional_str(order_obj.get("cancelledAt")),
        created_at_utc=optional_str(order_obj.get("createdAt")) or now_iso,
        synced_at_utc=now_iso,
    )
    with immediate_transaction(conn):
        shopify.upsert_order(order)
        _upsert_order_items(shopify, order_id, order_obj)
        for fulfillment in parse_order_fulfillments(order_id, order_obj, now_iso):
            shopify.upsert_fulfillment(fulfillment)
        for refund in parse_order_refunds(order_id, order_obj, now_iso):
            shopify.upsert_refund(refund)
        if cart_agent_ref is not None:
            reconcile_order_attribution(conn, order_id, settings)
    return order_id
