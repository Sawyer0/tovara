"""Stripe API Gateway adapter."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tovara_core.gateway.client import SpritesGatewayClient


class StripeGatewayAdapter:
    """Create and fetch Stripe checkout sessions through the gateway."""

    def __init__(self, client: SpritesGatewayClient) -> None:
        self._client = client

    async def create_checkout_session(
        self,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Create a Stripe Checkout Session."""
        return await self._client.request_json(
            "stripe",
            "v1/checkout/sessions",
            method="POST",
            json_body=dict(payload),
        )

    async def fetch_checkout_session(self, session_id: str) -> dict[str, Any]:
        """Fetch a Stripe Checkout Session by identifier."""
        return await self._client.request_json(
            "stripe",
            f"v1/checkout/sessions/{session_id}",
        )
