"""Shopify GraphQL order and line-item node parsing helpers."""

from __future__ import annotations

import hashlib
from typing import Any, cast

from tovara_core.facade_shopify_nodes import (
    as_mapping,
    as_nodes,
    decimal_cents,
    identifier_or_none,
    money_amount,
    text_or_none,
)
from tovara_core.storage import ShopifyOrderItemRecord, ShopifyOrderRecord


def _agent_ref(order: dict[str, Any]) -> str | None:
    for key in ("customAttributes", "noteAttributes", "note_attributes"):
        raw = order.get(key)
        if isinstance(raw, list):
            for item in cast(list[Any], raw):
                entry = as_mapping(item)
                if entry is not None and entry.get("key") == "_agent_ref":
                    ref = text_or_none(entry.get("value"))
                    if ref is not None:
                        return ref
        elif isinstance(raw, dict):
            mapping = cast(dict[str, Any], raw)
            ref = text_or_none(mapping.get("_agent_ref"))
            if ref is not None:
                return ref
    return None


def _customer_hash(order: dict[str, Any]) -> str | None:
    explicit = text_or_none(order.get("customerHash")) or text_or_none(order.get("customer_hash"))
    if explicit is not None:
        return explicit
    customer = as_mapping(order.get("customer"))
    if customer is None:
        return None
    customer_id = identifier_or_none(customer.get("id"))
    if customer_id is None:
        return None
    return hashlib.sha256(customer_id.encode("utf-8")).hexdigest()


def _customer_external_id(order: dict[str, Any]) -> str | None:
    customer = as_mapping(order.get("customer"))
    if customer is None:
        return None
    raw_id = identifier_or_none(customer.get("id"))
    if raw_id is None:
        return None
    candidate = raw_id.rsplit("/", 1)[-1]
    return candidate if candidate.isdigit() else None


def _order_total_cents(order: dict[str, Any]) -> int:
    raw_total = order.get("total_cents")
    if isinstance(raw_total, int) and not isinstance(raw_total, bool):
        return max(0, raw_total)
    price_set = money_amount(order.get("totalPriceSet"))
    if price_set is None:
        price_set = order.get("totalPrice") or order.get("total_price")
    return max(0, decimal_cents(money_amount(price_set)))


def _size_label(variant: dict[str, Any]) -> str | None:
    title = text_or_none(variant.get("title"))
    if title is not None and title.lower() != "default title":
        return title
    sku = text_or_none(variant.get("sku"))
    if sku is None:
        return None
    parts = [part.strip() for part in sku.replace("_", "-").replace("/", "-").split("-")]
    non_empty = [part for part in parts if part]
    return non_empty[-1] if non_empty else None


def _parse_order_item(item_node: Any, order_id: str, index: int) -> ShopifyOrderItemRecord | None:
    item = as_mapping(item_node)
    if item is None:
        return None
    line_item_id = identifier_or_none(item.get("id")) or f"{order_id}:line:{index}"
    variant = as_mapping(item.get("variant"))
    product = as_mapping(item.get("product"))
    variant_id = identifier_or_none(variant.get("id")) if variant is not None else None
    if variant_id is None:
        variant_id = identifier_or_none(item.get("variant_id"))
    product_id = identifier_or_none(product.get("id")) if product is not None else None
    if product_id is None and variant is not None:
        variant_product = as_mapping(variant.get("product"))
        if variant_product is not None:
            product_id = identifier_or_none(variant_product.get("id"))
    if product_id is None:
        product_id = identifier_or_none(item.get("product_id"))
    size_label = text_or_none(item.get("size_label"))
    if size_label is None and variant is not None:
        size_label = _size_label(variant)
    raw_quantity = item.get("quantity")
    quantity = (
        raw_quantity if isinstance(raw_quantity, int) and not isinstance(raw_quantity, bool) else 0
    )
    unit_raw = money_amount(item.get("originalUnitPriceSet"))
    if unit_raw is None:
        unit_raw = money_amount(item.get("priceSet"))
    if unit_raw is None:
        unit_raw = item.get("price")
    if unit_raw is None and variant is not None:
        unit_raw = money_amount(variant.get("price"))
    return ShopifyOrderItemRecord(
        line_item_id=line_item_id,
        order_id=order_id,
        product_id=product_id,
        variant_id=variant_id,
        size_label=size_label,
        quantity=max(0, quantity),
        unit_price_cents=max(0, decimal_cents(money_amount(unit_raw))),
    )


def parse_order_node(
    node: dict[str, Any], synced_at: str
) -> tuple[ShopifyOrderRecord, list[ShopifyOrderItemRecord]] | None:
    """Parse one Shopify order GraphQL node into order and line-item records."""
    order_id = identifier_or_none(node.get("id"))
    if order_id is None:
        return None
    created_at = text_or_none(node.get("createdAt")) or text_or_none(node.get("created_at_utc"))
    order = ShopifyOrderRecord(
        order_id=order_id,
        order_name=text_or_none(node.get("name")) or text_or_none(node.get("order_name")),
        customer_hash=_customer_hash(node),
        customer_external_id=_customer_external_id(node),
        financial_status=(
            status.lower()
            if (
                status := text_or_none(node.get("displayFinancialStatus"))
                or text_or_none(node.get("financial_status"))
            )
            else None
        ),
        fulfillment_status=(
            status.lower()
            if (
                status := text_or_none(node.get("displayFulfillmentStatus"))
                or text_or_none(node.get("fulfillment_status"))
            )
            else None
        ),
        total_cents=_order_total_cents(node),
        cart_agent_ref=_agent_ref(node),
        cancelled_at_utc=text_or_none(node.get("cancelledAt"))
        or text_or_none(node.get("cancelled_at_utc")),
        created_at_utc=created_at or synced_at,
        synced_at_utc=synced_at,
    )
    raw_items = node.get("lineItems") if "lineItems" in node else node.get("line_items")
    items = [
        parsed
        for index, item_node in enumerate(as_nodes(raw_items))
        if (parsed := _parse_order_item(item_node, order_id, index)) is not None
    ]
    return order, items
