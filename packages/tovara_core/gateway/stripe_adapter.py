"""Stripe API Gateway adapter."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tovara_core.gateway.client import SpritesGatewayClient


class StripeGatewayAdapter:
    """Create and fetch Stripe checkout sessions through the gateway."""

    def __init__(self, client: SpritesGatewayClient, provider: str = "stripe") -> None:
        self._client = client
        self._provider = provider

    async def create_checkout_session(
        self,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Create a Stripe Checkout Session.

        Stripe's Checkout Sessions endpoint requires form-encoded bodies with
        bracket-indexed line items (``line_items[0][price]``), so we flatten the
        JSON payload into that shape rather than sending JSON.
        """
        form: dict[str, Any] = {}
        for key, value in payload.items():
            if isinstance(value, list):
                for index, item in enumerate(value):
                    if isinstance(item, Mapping):
                        for sub_key, sub_value in item.items():
                            form[f"{key}[{index}][{sub_key}]"] = sub_value
                    else:
                        form[f"{key}[{index}]"] = item
            elif isinstance(value, Mapping):
                for sub_key, sub_value in value.items():
                    form[f"{key}[{sub_key}]"] = sub_value
            else:
                form[key] = value
        return await self._client.request_json(
            self._provider,
            "v1/checkout/sessions",
            method="POST",
            form_body=form,
        )

    async def fetch_checkout_session(self, session_id: str) -> dict[str, Any]:
        """Fetch a Stripe Checkout Session by identifier."""
        return await self._client.request_json(
            self._provider,
            f"v1/checkout/sessions/{session_id}",
        )
