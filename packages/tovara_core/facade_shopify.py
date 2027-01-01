"""Bounded Shopify GraphQL pagination and catalog/order ingestion for the facade."""

from __future__ import annotations

import sqlite3
from typing import Any, cast

from tovara_core.clock import Clock
from tovara_core.events import Sep3415EventService
from tovara_core.events.shopify_order_children import (
    parse_order_fulfillments,
    parse_order_refunds,
)
from tovara_core.facade_shopify_nodes import (
    as_mapping,
    parse_product_node,
    text_or_none,
)
from tovara_core.facade_shopify_orders import parse_order_node
from tovara_core.gateway import ShopifyGatewayAdapter
from tovara_core.settings import TovaraSettings
from tovara_core.sizing import ProductNotFoundError, SizeTableParseError, SizingTableService
from tovara_core.storage import ShopifyProductRecord, ShopifyRepository, SizingInquiryRepository

_MAX_SYNC_PAGES = 10


def _page_section(payload: dict[str, Any], key: str) -> tuple[list[Any], str | None]:
    data = as_mapping(payload.get("data"))
    if data is None:
        return [], None
    section = as_mapping(data.get(key))
    if section is None:
        return [], None
    raw_nodes = section.get("nodes")
    nodes = cast(list[Any], raw_nodes) if isinstance(raw_nodes, list) else []
    page_info = as_mapping(section.get("pageInfo"))
    if page_info is None or page_info.get("hasNextPage") is not True:
        return nodes, None
    cursor = text_or_none(page_info.get("endCursor"))
    return nodes, cursor


async def fetch_shopify_nodes(
    adapter: ShopifyGatewayAdapter, *, lookback_days: int
) -> tuple[list[Any], list[Any]]:
    """Fetch bounded product and order pages through the gateway adapter."""
    product_nodes: list[Any] = []
    cursor: str | None = None
    for _ in range(_MAX_SYNC_PAGES):
        nodes, next_cursor = _page_section(await adapter.fetch_products(cursor=cursor), "products")
        product_nodes.extend(nodes)
        if next_cursor is None:
            break
        cursor = next_cursor
    order_nodes: list[Any] = []
    cursor = None
    for _ in range(_MAX_SYNC_PAGES):
        nodes, next_cursor = _page_section(
            await adapter.fetch_orders(lookback_days=lookback_days, cursor=cursor), "orders"
        )
        order_nodes.extend(nodes)
        if next_cursor is None:
            break
        cursor = next_cursor
    return product_nodes, order_nodes


def _persist_products(
    catalog: ShopifyRepository,
    product_nodes: list[Any],
    synced_at: str,
    counts: dict[str, int],
) -> list[ShopifyProductRecord]:
    active_products: list[ShopifyProductRecord] = []
    for raw_node in product_nodes:
        node = as_mapping(raw_node)
        if node is None:
            continue
        parsed_product = parse_product_node(node, synced_at)
        if parsed_product is None:
            continue
        product, variants = parsed_product
        catalog.upsert_product(product)
        counts["products_synced"] += 1
        for variant in variants:
            catalog.upsert_variant(variant)
            counts["variants_synced"] += 1
        if (product.status or "active").lower() == "active":
            active_products.append(product)
    return active_products


def _persist_orders(
    catalog: ShopifyRepository,
    order_nodes: list[Any],
    synced_at: str,
    counts: dict[str, int],
) -> None:
    for raw_node in order_nodes:
        node = as_mapping(raw_node)
        if node is None:
            continue
        parsed_order = parse_order_node(node, synced_at)
        if parsed_order is None:
            continue
        order, items = parsed_order
        catalog.upsert_order(order)
        for fulfillment in parse_order_fulfillments(order.order_id, node, synced_at):
            catalog.upsert_fulfillment(fulfillment)
        for refund in parse_order_refunds(order.order_id, node, synced_at):
            catalog.upsert_refund(refund)
        counts["orders_synced"] += 1
        for item in items:
            if item.product_id is None and item.variant_id is not None:
                variant = catalog.get_variant(item.variant_id)
                if variant is not None:
                    item = item.model_copy(update={"product_id": variant.product_id})
            catalog.upsert_order_item(item)


def _extract_drafts_and_events(
    conn: sqlite3.Connection,
    clock: Clock,
    event_service: Sep3415EventService,
    active_products: list[ShopifyProductRecord],
    counts: dict[str, int],
) -> None:
    inquiries = SizingInquiryRepository(conn)
    sizing_tables = SizingTableService(conn, clock)
    for product in active_products:
        if inquiries.get_approved_size_table_for_product(product.product_id) is not None:
            continue
        try:
            sizing_tables.extract_draft(product.product_id)
            counts["draft_size_tables"] += 1
        except (SizeTableParseError, ProductNotFoundError):
            pass
        event_service.emit_event(
            "drop.product_detected",
            {
                "product_id": product.product_id,
                "title": product.title,
                "status": product.status or "active",
                "handle": product.handle,
                "has_approved_size_table": False,
                "published_at_utc": product.published_at_utc or product.synced_at_utc,
            },
        )
        counts["events_emitted"] += 1


def apply_shopify_sync(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    event_service: Sep3415EventService,
    product_nodes: list[Any],
    order_nodes: list[Any],
) -> dict[str, Any]:
    """Persist fetched Shopify nodes, draft size tables, and drop events."""
    del settings
    synced_at = clock.now_iso()
    catalog = ShopifyRepository(conn)
    counts = {
        "products_synced": 0,
        "variants_synced": 0,
        "orders_synced": 0,
        "draft_size_tables": 0,
        "events_emitted": 0,
    }
    active_products = _persist_products(catalog, product_nodes, synced_at, counts)
    _persist_orders(catalog, order_nodes, synced_at, counts)
    _extract_drafts_and_events(conn, clock, event_service, active_products, counts)
    return counts
