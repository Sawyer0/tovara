"""Opt-in live smoke checks for configured Fly Sprites Connectors."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import pytest

from tovara_core.clock import format_utc
from tovara_core.gateway import (
    GatewayTransportError,
    ReturnsGatewayAdapter,
    ShopifyGatewayAdapter,
    SpritesGatewayClient,
    StripeGatewayAdapter,
)
from tovara_core.settings import TovaraSettings, load_settings


@pytest.fixture(scope="module")
def settings() -> TovaraSettings:
    return load_settings()


async def _shopify(client: SpritesGatewayClient) -> dict[str, Any]:
    payload = await ShopifyGatewayAdapter(client).query_graphql(
        "query LiveConnectorCheck { shop { name myshopifyDomain } }"
    )
    assert not payload.get("errors"), payload
    assert isinstance(payload.get("data"), dict), payload
    return payload


async def _stripe_test_mode(client: SpritesGatewayClient) -> dict[str, Any]:
    balance = await client.request_json("stripe", "v1/balance")
    assert balance.get("livemode") is False, "Stripe connector must target Test Mode"
    price_id = (client.settings.stripe_price_id or "").strip()
    if price_id:
        adapter = StripeGatewayAdapter(client, provider="stripe")
        created = await adapter.create_checkout_session(
            {
                "mode": "subscription",
                "line_items": [{"price": price_id, "quantity": 1}],
                "client_reference_id": "live_smoke_check",
                "metadata": {"store_id": "1", "plan_tier": "paid_turnkey"},
                "success_url": "https://example.com/connect?upgrade=success",
                "cancel_url": "https://example.com/connect?upgrade=cancel",
            }
        )
        session_id = created.get("id")
        checkout_url = created.get("url")
        assert isinstance(session_id, str) and session_id
        assert isinstance(checkout_url, str) and checkout_url.startswith(
            "https://checkout.stripe.com/"
        )
        fetched = await adapter.fetch_checkout_session(session_id)
        assert fetched.get("livemode") is False
        assert fetched.get("status") == "open"
        assert fetched.get("mode") == "subscription"
    return balance


ConnectorProbe = Callable[[SpritesGatewayClient], Awaitable[dict[str, Any]]]


async def _meta(client: SpritesGatewayClient) -> dict[str, Any]:
    payload = await client.request_json(
        "meta", f"{client.settings.meta_graph_api_version}/me?fields=id,username"
    )
    assert payload.get("id"), payload
    return payload


async def _slack(client: SpritesGatewayClient) -> dict[str, Any]:
    payload = await client.request_json("slack", "auth.test", method="POST")
    assert payload.get("ok") is True, payload
    return payload


async def _resend(client: SpritesGatewayClient) -> dict[str, Any]:
    payload = await client.request_json("resend", "domains")
    assert isinstance(payload.get("data"), list), payload
    return payload


async def _llm(client: SpritesGatewayClient) -> dict[str, Any]:
    payload = await client.request_json("llm", "models")
    assert isinstance(payload.get("data"), list), payload
    return payload


async def _gorgias(client: SpritesGatewayClient) -> dict[str, Any]:
    return await client.request_json("gorgias", "api/tickets?limit=1")


async def _klaviyo(client: SpritesGatewayClient) -> dict[str, Any]:
    payload = await client.request_json(
        "klaviyo",
        "api/metrics/?page[size]=1",
        headers={
            "revision": client.settings.klaviyo_api_revision,
            "accept": "application/vnd.api+json",
        },
    )
    assert isinstance(payload.get("data"), list), payload
    return payload


async def _loop_returns(client: SpritesGatewayClient) -> dict[str, Any]:
    since_utc = format_utc(client.clock.now_utc() - timedelta(days=1))
    return await ReturnsGatewayAdapter(client).fetch_loop_returns(since_utc=since_utc, page_size=1)


async def _redo(client: SpritesGatewayClient) -> dict[str, Any]:
    since_utc = format_utc(client.clock.now_utc() - timedelta(days=1))
    return await ReturnsGatewayAdapter(client).fetch_redo_returns(since_utc=since_utc, limit=1)


@pytest.mark.live
@pytest.mark.parametrize(
    ("provider", "probe"),
    [
        ("shopify", _shopify),
        ("meta", _meta),
        ("slack", _slack),
        ("resend", _resend),
        ("llm", _llm),
        ("gorgias", _gorgias),
        ("klaviyo", _klaviyo),
        ("loop_returns", _loop_returns),
        ("redo", _redo),
        ("stripe", _stripe_test_mode),
    ],
    ids=[
        "shopify",
        "meta",
        "slack",
        "resend",
        "llm",
        "gorgias",
        "klaviyo",
        "loop-returns",
        "redo",
        "stripe-test-mode",
    ],
)
async def test_live_connector_read_only_probe(
    settings: TovaraSettings,
    provider: str,
    probe: ConnectorProbe,
) -> None:
    client = SpritesGatewayClient(settings, max_attempts=1)
    if not client.has_binding(provider):
        await client.aclose()
        pytest.skip(f"No Fly Sprites Connector is bound for {provider}")
    if provider == "redo" and not settings.redo_store_id:
        await client.aclose()
        pytest.skip("REDO_STORE_ID is required for the read-only Redo check")
    try:
        payload = await probe(client)
        assert isinstance(payload, dict)
    except GatewayTransportError as error:
        gateway_host = urlsplit(settings.gateway_base_url).hostname or ""
        if error.kind == "pre_connect" and gateway_host == "sprite.internal":
            pytest.skip("sprite.internal gateway is only reachable from inside a Fly Sprite")
        raise
    finally:
        await client.aclose()
