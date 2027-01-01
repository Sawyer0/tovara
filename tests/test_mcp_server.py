"""Integration tests for authenticated MCP tools and SEP-3415 events over HTTP."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import httpx
from fastapi import FastAPI
from services.mcp_api.auth import hash_capability_token
from services.mcp_api.main import create_sprite_app

from tests.clock import ManualClock
from tovara_core.clock import format_utc
from tovara_core.dispatch import ingest_or_coalesce_inquiry
from tovara_core.events.webhook_signer import verify_standard_webhook
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    EventsOutboxRepository,
    ShopifyProductRecord,
    ShopifyRepository,
    ShopifyVariantRecord,
    SizingInquiryRepository,
    StoreConfigRepository,
)

_MCP_TOKEN = "mcp-bearer-secret-token"
_CONNECTOR_IDS = {
    "shopify": "conn_shopify",
    "meta": "conn_meta",
    "slack": "conn_slack",
    "stripe": "conn_stripe",
    "resend": "conn_resend",
    "llm": "conn_llm",
}
_PROTOCOL_VERSION = "2025-06-18"


@dataclass
class AppEnv:
    app: FastAPI
    clock: ManualClock
    recorder: GatewayRecorder


class GatewayRecorder:
    def __init__(self, responder: Callable[[httpx.Request], httpx.Response]) -> None:
        self._responder = responder
        self.requests: list[httpx.Request] = []

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._responder(request)


@asynccontextmanager
async def _mcp_lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    http_app: Any = app.state.mcp_http_app
    async with http_app.lifespan(app):
        yield


async def _close_app(app: FastAPI) -> None:
    await app.state.facade.aclose()
    await app.state.event_service.aclose()
    conn: Any = app.state.conn
    conn.close()


def _make_app(tmp_path: Path, responder: Callable[[httpx.Request], httpx.Response]) -> AppEnv:
    clock = ManualClock()
    settings = TovaraSettings(
        data_dir=tmp_path / "data",
        gateway_base_url="http://sprite.internal/v1/gateway",
        connector_ids=dict(_CONNECTOR_IDS),
        app_env="local",
    )
    recorder = GatewayRecorder(responder)
    app = create_sprite_app(
        settings,
        clock,
        http_transport=httpx.MockTransport(recorder.respond),
    )
    conn: Any = app.state.conn
    StoreConfigRepository(conn).update_fields(
        {
            "shop_domain": "shop.example.com",
            "ig_user_id": "ig_user_1",
            "mcp_bearer_token_hash": hash_capability_token(_MCP_TOKEN),
            "webhook_ingress_token_hash": hash_capability_token("ingress-secret"),
        },
        clock,
    )
    return AppEnv(app=app, clock=clock, recorder=recorder)


def _seed_catalog(conn: Any) -> None:
    synced = "2026-01-01T00:00:00.000Z"
    shopify = ShopifyRepository(conn)
    shopify.upsert_product(
        ShopifyProductRecord(
            product_id="prod_1",
            title="Boxy Hoodie",
            handle="boxy-hoodie",
            body_html="<p>Heavyweight hoodie</p>",
            product_type="hoodies",
            status="active",
            metafields_json="{}",
            published_at_utc=synced,
            synced_at_utc=synced,
        )
    )
    shopify.upsert_variant(
        ShopifyVariantRecord(
            variant_id="var_l",
            numeric_variant_id="12345",
            product_id="prod_1",
            sku="HOOD-L",
            size_label="L",
            price_cents=4500,
            unit_cost_cents=None,
            available_qty=5,
            synced_at_utc=synced,
        )
    )


def _decode_rpc(response: httpx.Response) -> dict[str, Any]:
    content_type = response.headers.get("content-type", "")
    if "text/event-stream" in content_type:
        for line in reversed(response.text.splitlines()):
            if line.startswith("data:"):
                decoded: Any = json.loads(line.removeprefix("data:").strip())
                if isinstance(decoded, dict):
                    return cast(dict[str, Any], decoded)
        raise AssertionError("SSE response contained no JSON data line")
    decoded = response.json()
    assert isinstance(decoded, dict)
    return cast(dict[str, Any], decoded)


async def _rpc(
    client: httpx.AsyncClient,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    request_id: int = 1,
    token: str | None = _MCP_TOKEN,
) -> dict[str, Any]:
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "mcp-protocol-version": _PROTOCOL_VERSION,
    }
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        body["params"] = params
    response = await client.post("/mcp", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return _decode_rpc(response)


async def _initialize(client: httpx.AsyncClient) -> dict[str, Any]:
    return await _rpc(
        client,
        "initialize",
        {
            "protocolVersion": _PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "tovara-tests", "version": "0.1"},
        },
        request_id=1,
    )


def _tool_payload(response: dict[str, Any]) -> dict[str, Any]:
    result = response.get("result")
    assert isinstance(result, dict), response
    payload = cast(dict[str, Any], result)
    structured = payload.get("structuredContent")
    if isinstance(structured, dict):
        return cast(dict[str, Any], structured)
    content: Any = payload.get("content")
    assert isinstance(content, list) and content, response
    first = cast(list[Any], content)[0]
    assert isinstance(first, dict)
    text = cast(dict[str, Any], first).get("text")
    assert isinstance(text, str), response
    decoded: Any = json.loads(text)
    assert isinstance(decoded, dict)
    return cast(dict[str, Any], decoded)


def _is_tool_error(response: dict[str, Any]) -> bool:
    if "error" in response:
        return True
    result = response.get("result")
    if not isinstance(result, dict):
        return False
    return cast(dict[str, Any], result).get("isError") is True


async def _call_tool(
    client: httpx.AsyncClient, name: str, arguments: dict[str, Any], *, request_id: int = 10
) -> dict[str, Any]:
    return await _rpc(
        client,
        "tools/call",
        {"name": name, "arguments": arguments},
        request_id=request_id,
    )


async def test_mcp_auth_and_exact_tool_list(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    try:
        async with (
            _mcp_lifespan(env.app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=env.app), base_url="http://testserver"
            ) as client,
        ):
            init_body = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": _PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "t", "version": "1"},
                },
            }
            unauthorized = await client.post(
                "/mcp",
                json=init_body,
                headers={
                    "Accept": "application/json, text/event-stream",
                    "mcp-protocol-version": _PROTOCOL_VERSION,
                },
            )
            assert unauthorized.status_code == 401
            wrong = await client.post(
                "/mcp",
                json=init_body,
                headers={
                    "Authorization": "Bearer wrong-token",
                    "Accept": "application/json, text/event-stream",
                    "mcp-protocol-version": _PROTOCOL_VERSION,
                },
            )
            assert wrong.status_code == 401

            initialized = await _initialize(client)
            result = cast(dict[str, Any], initialized["result"])
            capabilities = cast(dict[str, Any], result["capabilities"])
            extensions = cast(dict[str, Any], capabilities["extensions"])
            assert "io.modelcontextprotocol/events" in extensions

            listed = await _rpc(client, "tools/list", {}, request_id=2)
            tools = cast(dict[str, Any], listed["result"])["tools"]
            names = sorted(str(tool["name"]) for tool in cast(list[Any], tools))
            assert names == [
                "approve_drop_size_table",
                "escalate_ig_inquiry",
                "extract_product_size_table",
                "run_margin_xray",
                "send_ig_sizing_reply",
                "set_outbound_pause",
                "sync_shopify_store",
            ]
    finally:
        await _close_app(env.app)


async def test_mcp_kill_switch_increments_epoch_and_fences_reply(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn: Any = env.app.state.conn
    _seed_catalog(conn)
    inquiry = ingest_or_coalesce_inquiry(
        conn,
        env.app.state.settings,
        env.clock,
        external_event_id="evt_comment_1",
        source_kind="comment",
        text="what size should I get?",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_reply_target_id="c_reply_1",
    )
    assert inquiry.status == "awaiting_agent"
    try:
        async with (
            _mcp_lifespan(env.app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=env.app), base_url="http://testserver"
            ) as client,
        ):
            await _initialize(client)
            paused_response = await _call_tool(
                client,
                "set_outbound_pause",
                {"paused": True, "reason": "drop pause"},
                request_id=2,
            )
            paused = _tool_payload(paused_response)
            assert paused["outbound_paused"] == 1
            assert paused["pause_reason"] == "drop pause"
            assert paused["session_epoch"] == 1
            stored_store = StoreConfigRepository(conn).get()
            assert stored_store.outbound_paused == 1
            assert stored_store.session_epoch == 1

            reply_response = await _call_tool(
                client,
                "send_ig_sizing_reply",
                {
                    "inquiry_id": inquiry.inquiry_id,
                    "idempotency_key": "key_1",
                    "recommended_size": "L",
                    "variant_id": "var_l",
                    "cited_measurements_cm": {"chest_cm": 60.96},
                    "reply_text": "Size L fits you best.",
                },
                request_id=3,
            )
            assert _is_tool_error(reply_response)
            assert env.recorder.requests == []
            stored_inquiry = SizingInquiryRepository(conn).get_inquiry(inquiry.inquiry_id)
            assert stored_inquiry is not None
            assert stored_inquiry.status == "awaiting_agent"
            assert stored_inquiry.idempotency_key is None
    finally:
        await _close_app(env.app)


async def test_mcp_sync_shopify_store_persists_catalog_and_emits_drop(tmp_path: Path) -> None:
    products_page: dict[str, Any] = {
        "data": {
            "products": {
                "nodes": [
                    {
                        "id": "gid://shopify/Product/501",
                        "title": "Boxy Hoodie",
                        "handle": "boxy-hoodie",
                        "status": "ACTIVE",
                        "bodyHtml": "<p>Heavyweight hoodie</p>",
                        "metafields": {
                            "nodes": [
                                {
                                    "namespace": "sizing",
                                    "key": "chart",
                                    "value": "S: chest 55 cm\nM: chest 58 cm\nL: chest 61 cm",
                                }
                            ]
                        },
                        "variants": {
                            "nodes": [
                                {
                                    "id": "gid://shopify/ProductVariant/12345",
                                    "sku": "HOOD-L",
                                    "title": "L",
                                    "availableForSale": True,
                                    "inventoryQuantity": 7,
                                    "price": "45.00",
                                    "inventoryItem": {
                                        "unitCost": {"amount": "20.00", "currencyCode": "USD"}
                                    },
                                }
                            ]
                        },
                    }
                ],
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }
        }
    }
    orders_page: dict[str, Any] = {
        "data": {
            "orders": {
                "nodes": [
                    {
                        "id": "gid://shopify/Order/101",
                        "name": "#1001",
                        "createdAt": "2025-12-01T00:00:00.000Z",
                        "displayFinancialStatus": "PAID",
                        "displayFulfillmentStatus": "FULFILLED",
                        "totalPriceSet": {"shopMoney": {"amount": "45.00"}},
                        "lineItems": {
                            "nodes": [
                                {
                                    "id": "gid://shopify/OrderLineItem/1",
                                    "sku": "HOOD-L",
                                    "quantity": 1,
                                    "title": "Boxy Hoodie",
                                    "variant": {
                                        "id": "gid://shopify/ProductVariant/12345",
                                        "title": "L",
                                        "sku": "HOOD-L",
                                    },
                                    "product": {"id": "gid://shopify/Product/501"},
                                    "originalUnitPriceSet": {
                                        "shopMoney": {"amount": "45.00", "currencyCode": "USD"}
                                    },
                                }
                            ]
                        },
                        "fulfillments": [
                            {
                                "id": "gid://shopify/Fulfillment/801",
                                "status": "SUCCESS",
                                "createdAt": "2025-12-02T10:00:00Z",
                                "inTransitAt": "2025-12-02T12:00:00Z",
                                "trackingInfo": [{"company": "Parcel", "number": "track-801"}],
                            }
                        ],
                        "refunds": [
                            {
                                "id": "gid://shopify/Refund/901",
                                "createdAt": "2025-12-03T10:00:00Z",
                                "note": "size exchange",
                                "refundLineItems": {
                                    "nodes": [
                                        {
                                            "lineItem": {"id": "gid://shopify/OrderLineItem/1"},
                                            "quantity": 1,
                                            "subtotalSet": {
                                                "shopMoney": {
                                                    "amount": "45.00",
                                                    "currencyCode": "USD",
                                                }
                                            },
                                        }
                                    ]
                                },
                            }
                        ],
                    }
                ],
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }
        }
    }

    def responder(request: httpx.Request) -> httpx.Response:
        body = cast(dict[str, Any], json.loads(request.content))
        query = str(body.get("query", ""))
        if "products(" in query:
            return httpx.Response(200, json=products_page)
        if "orders(" in query:
            return httpx.Response(200, json=orders_page)
        raise AssertionError(f"unexpected Shopify query: {query}")

    env = _make_app(tmp_path, responder)
    conn: Any = env.app.state.conn
    try:
        async with (
            _mcp_lifespan(env.app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=env.app), base_url="http://testserver"
            ) as client,
        ):
            await _initialize(client)
            response = await _call_tool(
                client, "sync_shopify_store", {"lookback_days": 90}, request_id=2
            )
            summary = _tool_payload(response)
            assert summary["products_synced"] == 1
            assert summary["variants_synced"] == 1
            assert summary["orders_synced"] == 1
            assert summary["draft_size_tables"] == 1
            assert summary["events_emitted"] == 1

            shopify = ShopifyRepository(conn)
            product = shopify.get_product("gid://shopify/Product/501")
            assert product is not None
            assert product.title == "Boxy Hoodie"
            variant = shopify.get_variant("gid://shopify/ProductVariant/12345")
            assert variant is not None
            assert variant.numeric_variant_id == "12345"
            assert variant.price_cents == 4500
            assert variant.unit_cost_cents == 2000
            assert variant.available_qty == 7
            assert variant.size_label == "L"
            order = shopify.get_order("gid://shopify/Order/101")
            assert order is not None
            assert order.total_cents == 4500
            assert order.financial_status == "paid"
            assert order.fulfillment_status == "fulfilled"
            items = shopify.list_order_items("gid://shopify/Order/101")
            assert len(items) == 1
            assert items[0].unit_price_cents == 4500
            assert items[0].product_id == "gid://shopify/Product/501"
            fulfillments = shopify.list_fulfillments("gid://shopify/Order/101")
            assert len(fulfillments) == 1
            assert fulfillments[0].carrier == "Parcel"
            assert fulfillments[0].shipment_status == "success"
            assert fulfillments[0].in_transit_at_utc == "2025-12-02T12:00:00Z"
            refunds = shopify.list_refunds("gid://shopify/Order/101")
            assert len(refunds) == 1
            assert refunds[0].line_item_id == "gid://shopify/OrderLineItem/1"
            assert refunds[0].refund_amount_cents == 4500
            assert items[0].variant_id == "gid://shopify/ProductVariant/12345"

            tables = SizingInquiryRepository(conn).list_size_tables_for_product(
                "gid://shopify/Product/501"
            )
            assert len(tables) == 1
            assert tables[0].status == "draft_parsed"
            approvals = SizingInquiryRepository(conn).get_approved_size_table_for_product(
                "gid://shopify/Product/501"
            )
            assert approvals is None

            events = EventsOutboxRepository(conn).poll_mcp_events("drop.product_detected", 0, 10)
            assert len(events) == 1
            payload = cast(dict[str, Any], json.loads(events[0].payload_json))
            assert payload["product_id"] == "gid://shopify/Product/501"
            assert payload["title"] == "Boxy Hoodie"
            assert payload["has_approved_size_table"] is False
            assert len(env.recorder.requests) == 2
    finally:
        await _close_app(env.app)


async def test_mcp_margin_xray_only_alerts_when_requested(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn: Any = env.app.state.conn
    shopify = ShopifyRepository(conn)
    old_published = format_utc(env.clock.now_utc() - timedelta(days=45))
    synced = env.clock.now_iso()
    shopify.upsert_product(
        ShopifyProductRecord(
            product_id="prod_trap",
            title="Trapped Hoodie",
            handle="trapped-hoodie",
            body_html=None,
            product_type="hoodies",
            status="active",
            metafields_json="{}",
            published_at_utc=old_published,
            synced_at_utc=synced,
        )
    )
    shopify.upsert_variant(
        ShopifyVariantRecord(
            variant_id="var_m",
            numeric_variant_id="200",
            product_id="prod_trap",
            sku="TRAP-M",
            size_label="M",
            price_cents=8500,
            unit_cost_cents=3000,
            available_qty=0,
            synced_at_utc=synced,
        )
    )
    shopify.upsert_variant(
        ShopifyVariantRecord(
            variant_id="var_xl",
            numeric_variant_id="201",
            product_id="prod_trap",
            sku="TRAP-XL",
            size_label="XL",
            price_cents=8500,
            unit_cost_cents=3000,
            available_qty=35,
            synced_at_utc=synced,
        )
    )
    try:
        async with (
            _mcp_lifespan(env.app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=env.app), base_url="http://testserver"
            ) as client,
        ):
            await _initialize(client)
            quiet = _tool_payload(
                await _call_tool(client, "run_margin_xray", {"emit_alert": False}, request_id=2)
            )
            assert quiet["alert_emitted"] is False
            assert len(cast(list[Any], quiet["checks"])) == 4
            outbox = EventsOutboxRepository(conn)
            assert outbox.poll_mcp_events("xray.alert_triggered", 0, 10) == []

            alerted = _tool_payload(
                await _call_tool(client, "run_margin_xray", {"emit_alert": True}, request_id=3)
            )
            assert alerted["alert_emitted"] is True
            checks = cast(list[dict[str, Any]], alerted["checks"])
            assert [check["check_id"] for check in checks] == [
                "size_curve_cash_trap",
                "bracketing_and_fake_vips",
                "bad_fit_high_refund_skus",
                "stalled_chargeback_exposure",
            ]
            events = outbox.poll_mcp_events("xray.alert_triggered", 0, 10)
            assert len(events) == 1
            payload = cast(dict[str, Any], json.loads(events[0].payload_json))
            assert payload["check_id"] == "size_curve_cash_trap"
            assert payload["confidence"] == "verified"
            assert payload["estimated_leak_cents"] == 105000
            assert payload["evidence"]
    finally:
        await _close_app(env.app)


async def test_mcp_sep3415_poll_subscribe_deliver_unsubscribe_and_ssrf(
    tmp_path: Path,
) -> None:
    verification_requests: list[httpx.Request] = []
    deliveries: list[httpx.Request] = []

    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.host == "93.184.216.34":
            decoded: Any = json.loads(request.content.decode("utf-8"))
            body = cast(dict[str, Any], decoded)
            if body.get("type") == "verification":
                verification_requests.append(request)
                return httpx.Response(200, json={"challenge": body["challenge"]})
            deliveries.append(request)
            return httpx.Response(200, json={"ok": True})
        raise AssertionError(f"unexpected outbound request: {request.url}")

    env = _make_app(tmp_path, responder)
    webhook_secret = "test-webhook-secret"
    try:
        async with (
            _mcp_lifespan(env.app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=env.app), base_url="http://testserver"
            ) as client,
        ):
            await _initialize(client)
            listed = await _rpc(client, "events/list", {}, request_id=2)
            definitions = cast(dict[str, Any], listed["result"])["events"]
            names = [str(item["name"]) for item in cast(list[Any], definitions)]
            assert set(names) == {
                "drop.product_detected",
                "ig.sizing_inquiry_received",
                "xray.alert_triggered",
                "billing.cap_or_failover_triggered",
            }

            empty_poll = await _rpc(
                client,
                "events/poll",
                {"name": "ig.sizing_inquiry_received", "cursor": None},
                request_id=3,
            )
            empty_result = cast(dict[str, Any], empty_poll["result"])
            assert empty_result["events"] == []
            assert empty_result["nextCursor"] == "cur_0"
            assert empty_result["hasMore"] is False

            await env.app.state.facade.emit_event(
                "ig.sizing_inquiry_received",
                {"inquiry_id": "inq_1", "status": "awaiting_agent"},
            )
            await env.app.state.facade.emit_event(
                "ig.sizing_inquiry_received",
                {"inquiry_id": "inq_2", "status": "awaiting_agent"},
            )

            first_poll = await _rpc(
                client,
                "events/poll",
                {"name": "ig.sizing_inquiry_received", "cursor": None},
                request_id=4,
            )
            first_result = cast(dict[str, Any], first_poll["result"])
            events = cast(list[dict[str, Any]], first_result["events"])
            assert [item["cursor"] for item in events] == ["cur_1", "cur_2"]
            assert [item["data"]["inquiry_id"] for item in events] == ["inq_1", "inq_2"]
            assert first_result["nextCursor"] == "cur_2"
            assert first_result["hasMore"] is False

            second_poll = await _rpc(
                client,
                "events/poll",
                {
                    "name": "ig.sizing_inquiry_received",
                    "cursor": "cur_1",
                },
                request_id=5,
            )
            second_result = cast(dict[str, Any], second_poll["result"])
            second_events = cast(list[dict[str, Any]], second_result["events"])
            assert [item["cursor"] for item in second_events] == ["cur_2"]
            assert second_events[0]["data"]["inquiry_id"] == "inq_2"

            subscribed = await _rpc(
                client,
                "events/subscribe",
                {
                    "name": "drop.product_detected",
                    "delivery": {
                        "url": "https://93.184.216.34/hooks/tovara",
                        "secret": webhook_secret,
                    },
                    "ttlMs": 600000,
                },
                request_id=6,
            )
            sub_result = cast(dict[str, Any], subscribed["result"])
            assert sub_result["resultType"] == "complete"
            assert str(sub_result["id"]).startswith("sub_")
            assert sub_result["cursor"] == "cur_2"
            assert sub_result["truncated"] is False
            assert len(verification_requests) == 1
            verification = verification_requests[0]
            verification_body = cast(
                dict[str, Any], json.loads(verification.content.decode("utf-8"))
            )
            assert verification_body["type"] == "verification"
            assert verify_standard_webhook(
                secret=webhook_secret,
                message_id=verification.headers["webhook-id"],
                timestamp=int(verification.headers["webhook-timestamp"]),
                payload=verification.content,
                signature_header=verification.headers["webhook-signature"],
            )

            await env.app.state.facade.emit_event(
                "drop.product_detected",
                {
                    "product_id": "prod_1",
                    "title": "Boxy Hoodie",
                    "status": "active",
                    "handle": "boxy-hoodie",
                    "has_approved_size_table": False,
                },
            )
            for _ in range(20):
                await env.app.state.runner.drain()
                if deliveries:
                    break
                await asyncio.sleep(0.01)
            assert len(deliveries) == 1
            delivered = deliveries[0]
            delivered_body = cast(dict[str, Any], json.loads(delivered.content.decode("utf-8")))
            assert delivered_body["name"] == "drop.product_detected"
            assert delivered_body["cursor"] == "cur_3"
            assert delivered_body["data"]["product_id"] == "prod_1"
            assert verify_standard_webhook(
                secret=webhook_secret,
                message_id=delivered.headers["webhook-id"],
                timestamp=int(delivered.headers["webhook-timestamp"]),
                payload=delivered.content,
                signature_header=delivered.headers["webhook-signature"],
            )

            unsubscribed = await _rpc(
                client,
                "events/unsubscribe",
                {"id": sub_result["id"]},
                request_id=7,
            )
            unsubscribe_result = cast(dict[str, Any], unsubscribed["result"])
            assert unsubscribe_result["id"] == sub_result["id"]
            assert unsubscribe_result["unsubscribed"] is True
            stored_sub = EventsOutboxRepository(env.app.state.conn)
            subscriptions = stored_sub.list_active_event_subscriptions(
                "drop.product_detected", env.clock.now_iso()
            )
            assert subscriptions == []

            request_count_before = len(env.recorder.requests)
            ssrf_attempt = await _rpc(
                client,
                "events/subscribe",
                {
                    "name": "drop.product_detected",
                    "delivery": {
                        "url": "https://sprite.internal/v1/gateway/shopify/conn/x",
                        "secret": webhook_secret,
                    },
                },
                request_id=8,
            )
            assert "error" in ssrf_attempt
            error = cast(dict[str, Any], ssrf_attempt["error"])
            assert error["code"] == -32602
            assert len(env.recorder.requests) == request_count_before

            link_local = await _rpc(
                client,
                "events/subscribe",
                {
                    "name": "drop.product_detected",
                    "delivery": {
                        "url": "https://169.254.169.254/latest/meta-data",
                        "secret": webhook_secret,
                    },
                },
                request_id=9,
            )
            assert "error" in link_local
            assert len(env.recorder.requests) == request_count_before
    finally:
        await _close_app(env.app)
