"""Pure payload, cursor, and line-item parsing for Loop Returns and Redo."""

from __future__ import annotations

from typing import Any, cast

from tovara_core.storage import (
    ShopifyOrderItemRecord,
    ShopifyOrderRecord,
    ShopifyVariantRecord,
)


def extract_return_entries(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract return objects from common Loop Returns and Redo envelopes."""
    for key in ("returns", "data", "items", "results"):
        value = payload.get(key)
        if isinstance(value, list):
            return [
                cast(dict[str, Any], item)
                for item in cast(list[Any], value)
                if isinstance(item, dict)
            ]
        if isinstance(value, dict):
            nested_map = cast(dict[str, Any], value)
            for nested_key in ("returns", "items", "nodes", "results"):
                nested = nested_map.get(nested_key)
                if isinstance(nested, list):
                    return [
                        cast(dict[str, Any], item)
                        for item in cast(list[Any], nested)
                        if isinstance(item, dict)
                    ]
    return []


def extract_next_cursor(payload: dict[str, Any]) -> str | None:
    """Extract a continuation cursor from top-level or nested pagination."""
    for key in ("next_cursor", "nextCursor", "cursor"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    pagination = payload.get("pagination")
    page_info = payload.get("pageInfo")
    if isinstance(page_info, dict):
        info = cast(dict[str, Any], page_info)
        if info.get("hasNextPage") is True:
            value = info.get("endCursor")
            return value if isinstance(value, str) and value else None
    if isinstance(pagination, dict):
        pagination_map = cast(dict[str, Any], pagination)
        value = pagination_map.get("next_cursor") or pagination_map.get("nextCursor")
        return value if isinstance(value, str) and value else None
    return None


def extract_has_more(payload: dict[str, Any]) -> bool:
    """Return whether a paginated provider response signals additional pages."""
    for key in ("has_more", "hasMore", "has_next_page", "hasNextPage"):
        value = payload.get(key)
        if isinstance(value, bool):
            return value
    pagination = payload.get("pagination")
    page_info = payload.get("pageInfo")
    if isinstance(page_info, dict):
        return cast(dict[str, Any], page_info).get("hasNextPage") is True
    if isinstance(pagination, dict):
        pagination_map = cast(dict[str, Any], pagination)
        value = pagination_map.get("has_more") or pagination_map.get("hasMore")
        return value is True
    return False


def text_value(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def identifier_text(value: Any) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return text_value(value)


def id_suffix(value: str | None) -> str | None:
    return value.rsplit("/", 1)[-1] if value else None


def first_id(mapping: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        found = identifier_text(mapping.get(key))
        if found is not None:
            return found
    return None


def first_text(mapping: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        found = text_value(mapping.get(key))
        if found is not None:
            return found
    return None


def extract_reason_rows(entry: dict[str, Any]) -> list[dict[str, Any]]:
    return_data = entry.get("return")
    if isinstance(return_data, dict):
        nested = {
            key: val for key, val in cast(dict[str, Any], return_data).items() if val is not None
        }
        entry = {**entry, **nested}
    for key in ("line_items", "lineItems", "items", "return_items", "returnItems"):
        value = entry.get(key)
        if isinstance(value, list):
            rows: list[dict[str, Any]] = []
            for item in cast(list[Any], value):
                if not isinstance(item, dict):
                    continue
                item_map = cast(dict[str, Any], item)
                reason = item_map.get("reason")
                if isinstance(reason, dict):
                    reason_map = cast(dict[str, Any], reason)
                    reason_label = first_text(reason_map, "label", "name", "description", "text")
                    merged = dict(item_map)
                    if reason_label is not None:
                        merged["return_reason"] = reason_label
                    rows.append(merged)
                else:
                    rows.append(item_map)
            return rows
    return [entry]


def parse_quantity(raw_qty: Any) -> int:
    if isinstance(raw_qty, int) and not isinstance(raw_qty, bool):
        return max(1, raw_qty)
    if isinstance(raw_qty, str) and raw_qty.strip().isdigit():
        return max(1, int(raw_qty.strip()))
    return 1


def resolve_order_id(
    orders_by_id: dict[str, ShopifyOrderRecord],
    orders_by_suffix: dict[str, str],
    orders_by_name: dict[str, str],
    raw_order_id: str | None,
    order_name: str | None,
) -> str | None:
    if raw_order_id is not None:
        if raw_order_id in orders_by_id:
            return raw_order_id
        suffix = id_suffix(raw_order_id)
        if suffix is not None and suffix in orders_by_suffix:
            return orders_by_suffix[suffix]
    if order_name is not None and order_name in orders_by_name:
        return orders_by_name[order_name]
    return raw_order_id


def _match_order_item(
    order_items: list[ShopifyOrderItemRecord],
    *,
    line_suffix: str | None,
    variant_suffix: str | None,
    product_suffix: str | None,
) -> ShopifyOrderItemRecord | None:
    if line_suffix:
        for item in order_items:
            if id_suffix(item.line_item_id) == line_suffix:
                return item
    if variant_suffix:
        for item in order_items:
            if item.variant_id and id_suffix(item.variant_id) == variant_suffix:
                return item
    if product_suffix:
        for item in order_items:
            if item.product_id and id_suffix(item.product_id) == product_suffix:
                return item
    return None


def resolve_line_item(
    order_items: list[ShopifyOrderItemRecord],
    variants_by_sku: dict[str, ShopifyVariantRecord],
    *,
    raw_product_id: str | None,
    raw_variant_id: str | None,
    raw_line_id: str | None,
    sku: str | None,
) -> tuple[str | None, str | None, str | None]:
    exact = _match_order_item(
        order_items,
        line_suffix=id_suffix(raw_line_id),
        variant_suffix=id_suffix(raw_variant_id),
        product_suffix=None,
    )
    if exact is not None:
        return (
            exact.product_id or raw_product_id,
            exact.variant_id or raw_variant_id,
            exact.line_item_id,
        )
    if sku and sku in variants_by_sku:
        match = variants_by_sku[sku]
        return match.product_id, match.variant_id, raw_line_id
    fallback = _match_order_item(
        order_items,
        line_suffix=None,
        variant_suffix=None,
        product_suffix=id_suffix(raw_product_id),
    )
    if fallback is not None:
        return fallback.product_id, fallback.variant_id or raw_variant_id, fallback.line_item_id
    return raw_product_id, raw_variant_id, raw_line_id
