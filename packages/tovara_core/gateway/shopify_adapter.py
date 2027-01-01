"""Read-only Shopify Admin Gateway adapter with GraphQL cost-floor pacing."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, timedelta
from typing import Any

from tovara_core.gateway.client import SpritesGatewayClient
from tovara_core.gateway.pacers import ShopifyCostPacer


class ShopifyGatewayAdapter:
    """Issue read-only Shopify Admin GraphQL queries through the gateway."""

    def __init__(
        self,
        client: SpritesGatewayClient,
        *,
        pacer: ShopifyCostPacer | None = None,
    ) -> None:
        self._client = client
        self._api_version = client.settings.shopify_api_version
        self._pacer = (
            pacer
            if pacer is not None
            else ShopifyCostPacer(client.settings.shopify_cost_floor_ratio)
        )

    async def query_graphql(
        self,
        query: str,
        variables: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """POST a GraphQL query and pause when the response cost is below floor."""
        path = f"admin/api/{self._api_version}/graphql.json"
        response = await self._client.request_json(
            "shopify",
            path,
            method="POST",
            json_body={"query": query, "variables": dict(variables or {})},
        )
        await self._pacer.pause_if_below_floor(response)
        return response

    async def fetch_orders(
        self,
        *,
        lookback_days: int = 90,
        cursor: str | None = None,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """Fetch one page of orders created within ``lookback_days``."""
        after_clause = f", after: {json.dumps(cursor)}" if cursor is not None else ""
        cutoff = self._client.clock.now_utc() - timedelta(days=lookback_days)
        cutoff_text = cutoff.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        query = (
            "query { orders("
            f"first: {page_size}{after_clause}, "
            f"query: \"created_at:>='{cutoff_text}'\") "
            "{ nodes { id name createdAt cancelledAt customer { id } "
            "displayFinancialStatus displayFulfillmentStatus totalPriceSet "
            "{ shopMoney { amount currencyCode } } "
            "customAttributes { key value } "
            "lineItems(first: 100) { nodes { id sku quantity title product { id } "
            "variant { id title sku } "
            "originalUnitPriceSet { shopMoney { amount currencyCode } } } } "
            "fulfillments { id status displayStatus createdAt updatedAt inTransitAt deliveredAt "
            "trackingInfo { company number url } } "
            "refunds { id createdAt note totalRefundedSet { shopMoney { amount currencyCode } } "
            "refundLineItems(first: 100) { nodes { lineItem { id } quantity "
            "subtotalSet { shopMoney { amount currencyCode } } } } } } "
            "pageInfo { hasNextPage endCursor } } }"
        )
        return await self.query_graphql(query)

    async def fetch_products(
        self,
        *,
        cursor: str | None = None,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """Fetch one page of products with variants and metafields."""
        after_clause = f", after: {json.dumps(cursor)}" if cursor is not None else ""
        query = (
            f"query {{ products(first: {page_size}{after_clause}) "
            "{ nodes { id title handle status descriptionHtml productType publishedAt "
            "variants(first: 50) { nodes { id sku title availableForSale inventoryQuantity "
            "price inventoryItem { unitCost { amount currencyCode } } } } "
            "metafields(first: 20) { nodes { namespace key value } } } "
            "pageInfo { hasNextPage endCursor } } }"
        )
        return await self.query_graphql(query)
