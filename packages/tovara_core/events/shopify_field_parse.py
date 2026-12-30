"""Pure parsing helpers for canonical Shopify GraphQL fields."""

from __future__ import annotations

import re
from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, cast

_SIZE_PATTERN = re.compile(
    r"(?:^|[^a-z0-9])(xxxl|xxl|xl|xs|2xl|3xl|small|medium|large|s|m|l|\d+(?:\.\d+)?)"
    r"(?=$|[^a-z0-9])",
    re.IGNORECASE,
)
_SIZE_ALIASES = {"small": "S", "medium": "M", "large": "L", "2xl": "XXL", "3xl": "XXXL"}
_DEFAULT_TITLE = "default title"


def as_mapping(value: object) -> Mapping[str, Any] | None:
    """Return a typed mapping view when value is mapping-like."""
    if isinstance(value, Mapping):
        return cast(Mapping[str, Any], value)
    return None


def optional_str(value: object) -> str | None:
    """Return non-empty string values, else None."""
    return value if isinstance(value, str) and value else None


def lower_str(value: object) -> str | None:
    """Return a lower-cased non-empty string, else None."""
    return value.lower() if isinstance(value, str) and value else None


def safe_int(value: object, default: int) -> int:
    """Parse an integer defensively for JSON scalar values."""
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def parse_money_cents(raw: Any) -> int:
    """Convert a Shopify Money/price value into integer minor units."""
    amount: Any = raw
    mapping = as_mapping(raw)
    if mapping is not None:
        for key in ("shopMoney", "amount"):
            value = mapping.get(key)
            if value is None:
                continue
            nested = as_mapping(value)
            amount = nested.get("amount") if nested is not None else value
            break
    if amount is None or isinstance(amount, bool):
        return 0
    try:
        decimal_value = Decimal(str(amount))
    except (InvalidOperation, ValueError):
        return 0
    if not decimal_value.is_finite():
        return 0
    return int((decimal_value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def extract_order_total_cents(order_obj: Mapping[str, Any]) -> int:
    """Read the authoritative order total from canonical Shopify fields."""
    for key in ("totalPriceSet", "total_price_set"):
        if key in order_obj:
            return parse_money_cents(order_obj.get(key))
    for key in ("totalPrice", "total_price", "total"):
        if key in order_obj:
            return parse_money_cents(order_obj.get(key))
    return 0


def _agent_ref_from_attributes(raw: object) -> str | None:
    mapping = as_mapping(raw)
    if mapping is not None:
        for key in ("_agent_ref", "agent_ref"):
            value = mapping.get(key)
            if isinstance(value, str) and value:
                return value
        attribute_key = mapping.get("key")
        attribute_value = mapping.get("value")
        if attribute_key in {"_agent_ref", "agent_ref"} and isinstance(attribute_value, str):
            return attribute_value or None
        return None
    if isinstance(raw, list):
        for item in cast(list[Any], raw):
            found = _agent_ref_from_attributes(item)
            if found:
                return found
    return None


def extract_agent_ref(order_obj: Mapping[str, Any]) -> str | None:
    """Read the ``_agent_ref`` custom attribute from an order."""
    for field in ("customAttributes", "note_attributes", "noteAttributes"):
        found = _agent_ref_from_attributes(order_obj.get(field))
        if found:
            return found
    return None


def metafields_to_mapping(raw: object) -> dict[str, Any]:
    """Convert Shopify metafield nodes into a nested namespace mapping."""
    mapping = as_mapping(raw)
    if mapping is not None and not isinstance(mapping.get("nodes"), list):
        return {str(key): value for key, value in mapping.items()}
    nodes: object = raw
    if mapping is not None:
        nodes = mapping.get("nodes")
    if not isinstance(nodes, list):
        return {}
    result: dict[str, Any] = {}
    for item in cast(list[Any], nodes):
        node = as_mapping(item)
        if node is None:
            continue
        key = node.get("key")
        if not isinstance(key, str) or not key:
            continue
        namespace_raw = node.get("namespace")
        namespace = namespace_raw if isinstance(namespace_raw, str) and namespace_raw else "custom"
        bucket = result.setdefault(namespace, {})
        if isinstance(bucket, dict):
            cast(dict[str, Any], bucket)[key] = node.get("value")
    return result


def _normalize_size_token(token: str) -> str:
    lowered = token.strip().lower()
    alias = _SIZE_ALIASES.get(lowered)
    if alias is not None:
        return alias
    if lowered in {"xs", "s", "m", "l", "xl", "xxl", "xxxl"}:
        return lowered.upper()
    return token.strip()


def size_label_from_variant(title: object, sku: object) -> str | None:
    """Derive a normalized size label from a variant title or SKU."""
    for candidate in (title, sku):
        if not isinstance(candidate, str):
            continue
        match = _SIZE_PATTERN.search(candidate)
        if match is not None:
            return _normalize_size_token(match.group(1))
    if isinstance(title, str) and title.strip() and title.strip().lower() != _DEFAULT_TITLE:
        return title.strip()
    return None


def trailing_numeric_id(raw: str, fallback: str) -> str:
    """Extract trailing decimal digits from a Shopify GID."""
    match = re.search(r"(\d+)$", raw.strip())
    return match.group(1) if match is not None else fallback
