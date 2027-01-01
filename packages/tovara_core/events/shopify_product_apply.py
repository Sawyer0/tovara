"""Persist authoritative Shopify fetch-back products and variants."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Mapping
from typing import Any

from tovara_core.clock import Clock
from tovara_core.events.shopify_field_parse import (
    as_mapping,
    lower_str,
    metafields_to_mapping,
    optional_str,
    parse_money_cents,
    size_label_from_variant,
    trailing_numeric_id,
)
from tovara_core.events.shopify_graphql import node_list
from tovara_core.sizing import SizeTableParseError, SizingTableService
from tovara_core.storage import (
    ShopifyProductRecord,
    ShopifyRepository,
    ShopifyVariantRecord,
    SizingInquiryRepository,
    immediate_transaction,
)


def _variant_nodes(product_obj: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    for key in ("variants", "productVariants"):
        raw = product_obj.get(key)
        if raw is not None:
            parsed = node_list(raw)
            if parsed:
                return parsed
    return []


def _variant_available_qty(node: Mapping[str, Any]) -> int:
    inventory = node.get("inventoryQuantity")
    if isinstance(inventory, int | float) and not isinstance(inventory, bool):
        return int(inventory)
    if isinstance(inventory, str):
        try:
            return int(inventory)
        except ValueError:
            pass
    available = node.get("availableForSale")
    return 1 if isinstance(available, bool) and available else 0


def _upsert_product_variants(
    shopify: ShopifyRepository,
    product_id: str,
    product_obj: Mapping[str, Any],
    synced_at_utc: str,
) -> None:
    for index, node in enumerate(_variant_nodes(product_obj)):
        variant_id = (
            optional_str(node.get("id"))
            or optional_str(node.get("variant_id"))
            or f"{product_id}:variant:{index}"
        )
        sku = optional_str(node.get("sku"))
        price_raw = node.get("price")
        if price_raw is None:
            price_raw = node.get("priceV2")
        unit_cost_raw = node.get("unitCost")
        if unit_cost_raw is None:
            unit_cost_raw = node.get("unit_cost")
        if unit_cost_raw is None:
            inventory_item = as_mapping(node.get("inventoryItem"))
            if inventory_item is not None:
                unit_cost_raw = inventory_item.get("unitCost")
        shopify.upsert_variant(
            ShopifyVariantRecord(
                variant_id=variant_id,
                numeric_variant_id=trailing_numeric_id(variant_id, str(index + 1)),
                product_id=product_id,
                sku=sku,
                size_label=size_label_from_variant(node.get("title"), sku),
                price_cents=parse_money_cents(price_raw),
                unit_cost_cents=(
                    parse_money_cents(unit_cost_raw) if unit_cost_raw is not None else None
                ),
                available_qty=_variant_available_qty(node),
                synced_at_utc=synced_at_utc,
            )
        )


def apply_shopify_products(
    conn: sqlite3.Connection,
    clock: Clock,
    payload: Mapping[str, Any],
    product_objects: list[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Upsert canonical products/variants and return drop-detection events."""
    shopify = ShopifyRepository(conn)
    inquiries = SizingInquiryRepository(conn)
    now_iso = clock.now_iso()
    event_payloads: list[dict[str, Any]] = []
    for product_obj in product_objects:
        product_id = optional_str(product_obj.get("id")) or optional_str(payload.get("product_id"))
        if product_id is None:
            continue
        title = optional_str(product_obj.get("title")) or ""
        handle = optional_str(product_obj.get("handle"))
        status = lower_str(product_obj.get("status"))
        record = ShopifyProductRecord(
            product_id=product_id,
            title=title,
            handle=handle,
            body_html=optional_str(
                product_obj.get("descriptionHtml")
                or product_obj.get("bodyHtml")
                or product_obj.get("body_html")
            ),
            product_type=optional_str(
                product_obj.get("productType", product_obj.get("product_type"))
            ),
            status=status,
            metafields_json=json.dumps(
                metafields_to_mapping(product_obj.get("metafields")), sort_keys=True
            ),
            published_at_utc=optional_str(
                product_obj.get("publishedAt", product_obj.get("published_at"))
            ),
            synced_at_utc=now_iso,
        )
        with immediate_transaction(conn):
            shopify.upsert_product(record)
            _upsert_product_variants(shopify, product_id, product_obj, now_iso)
        if status != "active" or inquiries.get_approved_size_table_for_product(product_id):
            continue
        if not inquiries.list_size_tables_for_product(product_id):
            with contextlib.suppress(SizeTableParseError):
                SizingTableService(conn, clock).extract_draft(product_id)
        event_payloads.append(
            {
                "product_id": product_id,
                "title": title,
                "handle": handle,
                "status": status,
                "has_approved_size_table": False,
                "detected_at_utc": now_iso,
            }
        )
    return event_payloads
