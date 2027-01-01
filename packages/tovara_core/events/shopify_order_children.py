"""Parse canonical Shopify fulfillment and refund child records."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from tovara_core.events.shopify_field_parse import (
    as_mapping,
    optional_str,
    parse_money_cents,
    safe_int,
)
from tovara_core.events.shopify_graphql import node_list
from tovara_core.storage import ShopifyFulfillmentRecord, ShopifyRefundRecord


def parse_order_fulfillments(
    order_id: str, order_obj: Mapping[str, Any], synced_at: str
) -> list[ShopifyFulfillmentRecord]:
    """Parse fulfillment records embedded in a canonical Shopify order."""
    records: list[ShopifyFulfillmentRecord] = []
    for index, node in enumerate(node_list(order_obj.get("fulfillments"))):
        fulfillment_id = optional_str(node.get("id")) or f"{order_id}:fulfillment:{index}"
        tracking = node.get("trackingInfo")
        tracking_items: list[Any] = (
            cast(list[Any], tracking) if isinstance(tracking, list) else [tracking]
        )
        first_tracking = next(
            (as_mapping(item) for item in tracking_items if as_mapping(item)), None
        )
        status = optional_str(node.get("displayStatus")) or optional_str(node.get("status"))
        records.append(
            ShopifyFulfillmentRecord(
                fulfillment_id=fulfillment_id,
                order_id=order_id,
                carrier=optional_str(first_tracking.get("company")) if first_tracking else None,
                shipment_status=status.lower() if status else None,
                in_transit_at_utc=optional_str(node.get("inTransitAt")),
                last_scan_at_utc=optional_str(node.get("updatedAt")),
                delivered_at_utc=optional_str(node.get("deliveredAt")),
                created_at_utc=optional_str(node.get("createdAt")) or synced_at,
            )
        )
    return records


def parse_order_refunds(
    order_id: str, order_obj: Mapping[str, Any], synced_at: str
) -> list[ShopifyRefundRecord]:
    """Parse refund records, retaining line item attribution when available."""
    records: list[ShopifyRefundRecord] = []
    for refund_index, node in enumerate(node_list(order_obj.get("refunds"))):
        refund_id = optional_str(node.get("id")) or f"{order_id}:refund:{refund_index}"
        created_at = optional_str(node.get("createdAt")) or synced_at
        line_items = node_list(node.get("refundLineItems"))
        if not line_items:
            records.append(
                ShopifyRefundRecord(
                    refund_id=refund_id,
                    order_id=order_id,
                    line_item_id=None,
                    quantity=0,
                    refund_amount_cents=max(0, parse_money_cents(node.get("totalRefundedSet"))),
                    reason_code=optional_str(node.get("note")),
                    created_at_utc=created_at,
                )
            )
            continue
        for line_index, line in enumerate(line_items):
            line_item = as_mapping(line.get("lineItem"))
            line_item_id = optional_str(line_item.get("id")) if line_item else None
            records.append(
                ShopifyRefundRecord(
                    refund_id=f"{refund_id}:{line_index}",
                    order_id=order_id,
                    line_item_id=line_item_id,
                    quantity=max(0, safe_int(line.get("quantity"), 0)),
                    refund_amount_cents=max(0, parse_money_cents(line.get("subtotalSet"))),
                    reason_code=optional_str(node.get("note")),
                    created_at_utc=created_at,
                )
            )
    return records
