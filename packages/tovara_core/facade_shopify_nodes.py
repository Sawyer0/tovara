"""Shopify GraphQL product node parsing helpers."""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, cast

from tovara_core.storage import ShopifyProductRecord, ShopifyVariantRecord

_TRAILING_DIGITS = re.compile(r"(\d+)$")


def as_mapping(value: Any) -> dict[str, Any] | None:
    """Return a typed dictionary when value is a mapping."""
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    return None


def as_nodes(value: Any) -> list[Any]:
    """Return the ``nodes`` list inside a GraphQL connection object."""
    mapping = as_mapping(value)
    if mapping is None:
        return []
    raw = mapping.get("nodes")
    if isinstance(raw, list):
        return cast(list[Any], raw)
    return []


def text_or_none(value: Any) -> str | None:
    """Return a stripped non-empty string or None."""
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    return None


def identifier_or_none(value: Any) -> str | None:
    """Return a string identifier from a string or integer value."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (str, int)):
        text = str(value).strip()
        return text if text else None
    return None


def decimal_cents(value: Any) -> int:
    """Convert a decimal major-unit amount (string/number) into integer cents."""
    if value is None or isinstance(value, bool):
        return 0
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return 0
    if not amount.is_finite():
        return 0
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def money_amount(value: Any) -> Any:
    """Extract a decimal major-unit amount from Money or MoneyBag shapes."""
    mapping = as_mapping(value)
    if mapping is None:
        return value
    if "amount" in mapping:
        return mapping.get("amount")
    for key in ("shopMoney", "presentmentMoney"):
        nested = as_mapping(mapping.get(key))
        if nested is not None:
            return nested.get("amount")
    return None


def _parse_metafields(raw_metafields: Any) -> str:
    collected: dict[str, dict[str, str]] = {}
    for node in as_nodes(raw_metafields):
        entry = as_mapping(node)
        if entry is None:
            continue
        namespace = text_or_none(entry.get("namespace")) or "custom"
        key = text_or_none(entry.get("key"))
        value = entry.get("value")
        if key is None or value is None:
            continue
        serialized = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
        collected.setdefault(namespace, {})[key] = serialized
    return json.dumps(collected, sort_keys=True)


def _size_label(variant: dict[str, Any]) -> str | None:
    title = text_or_none(variant.get("title"))
    if title is not None and title.lower() != "default title":
        return title
    sku = text_or_none(variant.get("sku"))
    if sku is None:
        return None
    parts = [part.strip() for part in re.split(r"[-_/]", sku) if part.strip()]
    return parts[-1] if parts else None


def _available_qty(variant: dict[str, Any]) -> int:
    quantity = variant.get("inventoryQuantity")
    if isinstance(quantity, int) and not isinstance(quantity, bool):
        return quantity
    if variant.get("availableForSale") is False:
        return 0
    return 1


def _unit_cost_cents(variant: dict[str, Any]) -> int | None:
    raw = variant.get("unit_cost_cents")
    if raw is None:
        raw = money_amount(variant.get("unitCost"))
        inventory_item = as_mapping(variant.get("inventoryItem"))
        if raw is None and inventory_item is not None:
            raw = money_amount(inventory_item.get("unitCost"))
    if raw is None:
        return None
    if isinstance(raw, int) and not isinstance(raw, bool):
        return max(0, raw)
    return max(0, decimal_cents(raw))


def _parse_variant(
    variant_node: Any, product_id: str, synced_at: str
) -> ShopifyVariantRecord | None:
    variant = as_mapping(variant_node)
    if variant is None:
        return None
    variant_id = identifier_or_none(variant.get("id"))
    if variant_id is None:
        return None
    digits = _TRAILING_DIGITS.search(variant_id)
    numeric = digits.group(1) if digits is not None else variant_id.rsplit("/", 1)[-1]
    price_cents = decimal_cents(money_amount(variant.get("price")))
    raw_price = variant.get("price_cents")
    if isinstance(raw_price, int) and not isinstance(raw_price, bool):
        price_cents = raw_price
    return ShopifyVariantRecord(
        variant_id=variant_id,
        numeric_variant_id=numeric,
        product_id=product_id,
        sku=text_or_none(variant.get("sku")),
        size_label=_size_label(variant),
        price_cents=max(0, price_cents),
        unit_cost_cents=_unit_cost_cents(variant),
        available_qty=_available_qty(variant),
        synced_at_utc=synced_at,
    )


def parse_product_node(
    node: dict[str, Any], synced_at: str
) -> tuple[ShopifyProductRecord, list[ShopifyVariantRecord]] | None:
    """Parse one Shopify product GraphQL node into catalog records."""
    product_id = identifier_or_none(node.get("id"))
    if product_id is None:
        return None
    body_html = (
        text_or_none(node.get("bodyHtml"))
        or text_or_none(node.get("body_html"))
        or text_or_none(node.get("descriptionHtml"))
    )
    product = ShopifyProductRecord(
        product_id=product_id,
        title=text_or_none(node.get("title")) or "Untitled product",
        handle=text_or_none(node.get("handle")),
        body_html=body_html,
        product_type=text_or_none(node.get("productType"))
        or text_or_none(node.get("product_type")),
        status=text_or_none(node.get("status")),
        metafields_json=_parse_metafields(node.get("metafields")),
        published_at_utc=text_or_none(node.get("publishedAt"))
        or text_or_none(node.get("published_at_utc")),
        synced_at_utc=synced_at,
    )
    variants = [
        parsed
        for variant_node in as_nodes(node.get("variants"))
        if (parsed := _parse_variant(variant_node, product_id, synced_at)) is not None
    ]
    return product, variants
