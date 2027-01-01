"""Read-only Shopify GraphQL fetch-back queries and canonical response extraction."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from tovara_core.events.shopify_field_parse import as_mapping

ORDER_FETCH_QUERY = """
query TovaraOrderFetch($id: ID!) {
  order(id: $id) {
    id
    name
    createdAt
    cancelledAt
    displayFinancialStatus
    displayFulfillmentStatus
    customer { id }
    totalPriceSet { shopMoney { amount currencyCode } }
    customAttributes { key value }
    lineItems(first: 100) {
      nodes {
        id
        sku
        quantity
        title
        product { id }
        variant { id title sku }
        originalUnitPriceSet { shopMoney { amount currencyCode } }
      }
    }
    fulfillments { id status displayStatus createdAt updatedAt inTransitAt deliveredAt
      trackingInfo { company number url } }
    refunds {
      id createdAt note
      totalRefundedSet { shopMoney { amount currencyCode } }
      refundLineItems(first: 100) {
        nodes { lineItem { id } quantity subtotalSet { shopMoney { amount currencyCode } } }
      }
    }
  }
}
""".strip()

PRODUCT_FETCH_QUERY = """
query TovaraProductFetch($id: ID!) {
  product(id: $id) {
    id
    title
    handle
    status
    descriptionHtml
    productType
    publishedAt
    variants(first: 100) {
      nodes {
        id
        sku
        title
        availableForSale
        inventoryQuantity
        price
        inventoryItem { unitCost { amount currencyCode } }
      }
    }
    metafields(first: 50) {
      nodes { namespace key value }
    }
  }
}
""".strip()


def _unwrap_data(response: Mapping[str, Any]) -> Mapping[str, Any]:
    data = as_mapping(response.get("data"))
    return data if data is not None else response


def _looks_like_order(value: Mapping[str, Any]) -> bool:
    keys = {
        "lineItems",
        "line_items",
        "totalPriceSet",
        "totalPrice",
        "total_price",
        "displayFinancialStatus",
        "financial_status",
        "total",
    }
    return any(key in value for key in keys)


def _looks_like_product(value: Mapping[str, Any]) -> bool:
    return any(key in value for key in ("variants", "productVariants", "metafields", "title"))


def node_list(raw: object) -> list[Mapping[str, Any]]:
    """Return a list of mapping nodes from a Shopify connection or array."""
    items: object = raw
    mapping = as_mapping(raw)
    if mapping is not None:
        items = mapping.get("nodes")
    if not isinstance(items, list):
        return []
    parsed: list[Mapping[str, Any]] = []
    for item in cast(list[Any], items):
        parsed_item = as_mapping(item)
        if parsed_item is not None:
            parsed.append(parsed_item)
    return parsed


def extract_order_object(response: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """Extract the canonical order object from a Shopify GraphQL response."""
    data = _unwrap_data(response)
    direct = as_mapping(data.get("order"))
    if direct is not None:
        return direct
    node = as_mapping(data.get("node"))
    if node is not None and (_looks_like_order(node) or not _looks_like_product(node)):
        return node
    orders = node_list(data.get("orders"))
    if orders:
        return orders[0]
    if _looks_like_order(data):
        return data
    return None


def extract_product_objects(
    response: Mapping[str, Any], requested_id: str | None
) -> list[Mapping[str, Any]]:
    """Extract one or more canonical product objects from a GraphQL response."""
    data = _unwrap_data(response)
    candidates: list[Mapping[str, Any]] = []
    direct = as_mapping(data.get("product"))
    if direct is not None:
        candidates.append(direct)
    product_list = node_list(data.get("products"))
    if product_list:
        candidates.extend(product_list)
    if not candidates:
        node = as_mapping(data.get("node"))
        if node is not None and (_looks_like_product(node) or not _looks_like_order(node)):
            candidates.append(node)
        elif _looks_like_product(data):
            candidates.append(data)
    if requested_id is not None:
        exact = [
            item
            for item in candidates
            if item.get("id") == requested_id or not isinstance(item.get("id"), str)
        ]
        if exact:
            return exact
        suffix = [
            item
            for item in candidates
            if isinstance(item.get("id"), str)
            and (
                str(item.get("id")).endswith(requested_id)
                or requested_id.endswith(str(item.get("id")))
            )
        ]
        if suffix:
            return suffix
    return candidates
