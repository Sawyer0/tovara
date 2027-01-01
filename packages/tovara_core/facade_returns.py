"""Fetch, normalize, resolve, and persist structured return reason feeds."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import timedelta
from typing import Any, cast

from tovara_core.clock import Clock, format_utc
from tovara_core.gateway.returns_adapter import ReturnProvider, ReturnsGatewayAdapter
from tovara_core.returns.classifier import classify_return_reason, normalize_return_outcome
from tovara_core.returns.parser import (
    extract_has_more,
    extract_next_cursor,
    extract_reason_rows,
    extract_return_entries,
    first_id,
    first_text,
    parse_quantity,
    resolve_line_item,
    resolve_order_id,
)
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    ReturnReasonRecord,
    ReturnReasonRepository,
    ShopifyOrderItemRecord,
    ShopifyRepository,
    immediate_transaction,
)


async def fetch_return_payloads(
    adapter: ReturnsGatewayAdapter, *, lookback_days: int, max_pages: int
) -> list[tuple[ReturnProvider, dict[str, Any]]]:
    """Fetch configured provider pages, bounded by ``max_pages`` per provider."""
    if lookback_days < 1 or max_pages < 1:
        raise ValueError("return lookback_days and max_pages must be positive")
    since_utc = format_utc(adapter.clock.now_utc() - timedelta(days=lookback_days))
    payloads: list[tuple[ReturnProvider, dict[str, Any]]] = []
    for provider in adapter.configured_providers():
        cursor: str | None = None
        next_page_url: str | None = None
        for page in range(1, max_pages + 1):
            if provider == "loop_returns":
                payload = await adapter.fetch_loop_returns(
                    since_utc=since_utc, page=page, next_page_url=next_page_url
                )
            else:
                payload = await adapter.fetch_redo_returns(since_utc=since_utc, cursor=cursor)
            payloads.append((provider, payload))
            page_items = extract_return_entries(payload)
            next_cursor = extract_next_cursor(payload)
            next_page = payload.get("nextPageUrl")
            next_page_url = next_page if isinstance(next_page, str) and next_page else None
            if not page_items:
                break
            if provider == "redo" and next_cursor is None:
                break
            if (
                provider == "loop_returns"
                and not extract_has_more(payload)
                and next_cursor is None
                and next_page_url is None
            ):
                break
            cursor = next_cursor
    return payloads


def apply_return_reason_sync(
    conn: sqlite3.Connection,
    clock: Clock,
    payloads: list[tuple[ReturnProvider, dict[str, Any]]],
) -> int:
    """Resolve provider items against Shopify rows and idempotently upsert reasons."""
    shopify = ShopifyRepository(conn)
    repository = ReturnReasonRepository(conn)
    synced_at = clock.now_iso()
    orders = shopify.list_orders()
    orders_by_id = {order.order_id: order for order in orders}
    orders_by_suffix = {order.order_id.rsplit("/", 1)[-1]: order.order_id for order in orders}
    orders_by_name = {order.order_name: order.order_id for order in orders if order.order_name}
    variants_by_sku = {variant.sku: variant for variant in shopify.list_variants() if variant.sku}
    items_by_order: dict[str, list[ShopifyOrderItemRecord]] = {}
    for order_item in shopify.list_order_items():
        items_by_order.setdefault(order_item.order_id, []).append(order_item)
    count = 0
    with immediate_transaction(conn):
        for provider, payload in payloads:
            for entry in extract_return_entries(payload):
                return_value = entry.get("return")
                if isinstance(return_value, dict):
                    nested = {
                        key: val
                        for key, val in cast(dict[str, Any], return_value).items()
                        if val is not None
                    }
                    entry = {**entry, **nested}
                external_id = first_id(
                    entry, "id", "return_id", "returnId", "external_id", "externalId"
                )
                if external_id is None:
                    continue
                order_val = entry.get("order")
                order_map = cast(dict[str, Any], order_val) if isinstance(order_val, dict) else {}
                raw_order_id = first_id(entry, "order_id", "orderId") or first_id(order_map, "id")
                order_name = first_text(entry, "order_name", "orderName") or first_text(
                    order_map, "name"
                )
                order_id = resolve_order_id(
                    orders_by_id, orders_by_suffix, orders_by_name, raw_order_id, order_name
                )
                parent_reason = (
                    first_text(
                        entry, "return_reason", "parent_return_reason", "reason", "reason_name"
                    )
                    or "Unspecified"
                )
                parent_reason_data = entry.get("reason")
                if isinstance(parent_reason_data, dict):
                    parent_reason = (
                        first_text(
                            cast(dict[str, Any], parent_reason_data),
                            "label",
                            "name",
                            "description",
                            "text",
                        )
                        or parent_reason
                    )
                outcome_value = first_text(
                    entry, "outcome", "resolution", "disposition", "return_type", "type"
                )
                order_items = items_by_order.get(order_id, []) if order_id else []
                for index, item in enumerate(extract_reason_rows(entry)):
                    raw_reason = (
                        first_text(
                            item, "return_reason", "parent_return_reason", "reason", "reason_name"
                        )
                        or parent_reason
                    )
                    raw_outcome = (
                        first_text(item, "outcome", "resolution", "disposition", "return_type")
                        or outcome_value
                    )
                    sku = first_text(item, "sku")
                    product_id, variant_id, line_id = resolve_line_item(
                        order_items,
                        variants_by_sku,
                        raw_product_id=first_id(item, "product_id", "productId"),
                        raw_variant_id=first_id(item, "variant_id", "variantId"),
                        raw_line_id=first_id(
                            item, "provider_line_item_id", "line_item_id", "lineItemId"
                        ),
                        sku=sku,
                    )
                    item_key = line_id or variant_id or sku or str(index)
                    record = ReturnReasonRecord(
                        return_reason_id=f"{provider}:{external_id}:{item_key}",
                        source_provider=provider,
                        external_return_id=external_id,
                        order_id=order_id,
                        order_name=order_name,
                        product_id=product_id,
                        variant_id=variant_id,
                        line_item_id=line_id,
                        sku=sku,
                        raw_reason=raw_reason,
                        fit_category=classify_return_reason(raw_reason),
                        outcome=normalize_return_outcome(raw_outcome),
                        quantity=parse_quantity(item.get("quantity", 1)),
                        created_at_utc=first_text(entry, "created_at", "createdAt") or synced_at,
                        synced_at_utc=synced_at,
                    )
                    repository.upsert_return_reason(record)
                    count += 1
    return count


async def sync_configured_returns(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    adapter: ReturnsGatewayAdapter,
    *,
    lookback_days: int,
) -> int:
    """Fetch configured provider pages and persist normalized reasons off-loop."""
    if not adapter.configured_providers():
        return 0
    payloads = await fetch_return_payloads(
        adapter, lookback_days=lookback_days, max_pages=settings.returns_sync_page_limit
    )
    return await asyncio.to_thread(apply_return_reason_sync, conn, clock, payloads)
