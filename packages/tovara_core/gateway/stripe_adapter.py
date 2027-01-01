"""Stripe API Gateway adapter."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, cast

from tovara_core.gateway.client import SpritesGatewayClient


def _stripe_form_value(value: Any) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def _flatten_stripe_form(payload: Mapping[str, Any]) -> dict[str, str]:
    """Flatten Stripe's nested form fields into its bracket notation."""
    form: dict[str, str] = {}
    for key, value in payload.items():
        if isinstance(value, list):
            for index, item in enumerate(cast(Sequence[Any], value)):
                if isinstance(item, Mapping):
                    item_mapping = cast(Mapping[str, Any], item)
                    for sub_key, sub_value in item_mapping.items():
                        form[f"{key}[{index}][{sub_key}]"] = _stripe_form_value(sub_value)
                else:
                    form[f"{key}[{index}]"] = _stripe_form_value(item)
        elif isinstance(value, Mapping):
            nested = cast(Mapping[str, Any], value)
            for sub_key, sub_value in nested.items():
                form[f"{key}[{sub_key}]"] = _stripe_form_value(sub_value)
        else:
            form[key] = _stripe_form_value(value)
    return form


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
        form = _flatten_stripe_form(payload)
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
