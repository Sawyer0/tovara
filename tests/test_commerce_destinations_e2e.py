"""End-to-end tests for Phase 6 Gorgias, Klaviyo, and Loop/Redo integrations."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.clock import ManualClock
from tovara_core.dispatch import PolicyRejectionError
from tovara_core.events.outbox_runner import OutboxRunner
from tovara_core.events.shopify_order_apply import apply_shopify_order
from tovara_core.facade import McpCoreFacade
from tovara_core.facade_returns import apply_return_reason_sync, fetch_return_payloads
from tovara_core.gateway import (
    GorgiasGatewayAdapter,
    KlaviyoGatewayAdapter,
    ReturnsGatewayAdapter,
    SpritesGatewayClient,
)
from tovara_core.gateway.http_guards import sanitize_headers
from tovara_core.returns.classifier import classify_return_reason
from tovara_core.settings import TovaraSettings, load_settings
from tovara_core.storage import (
    EventsOutboxRepository,
    IgInquiryRecord,
    ReturnReasonRepository,
    ShopifyFulfillmentRecord,
    ShopifyOrderItemRecord,
    ShopifyOrderRecord,
    ShopifyProductRecord,
    ShopifyRefundRecord,
    ShopifyRepository,
    ShopifyVariantRecord,
    SizingInquiryRepository,
    SkuSizeTableRecord,
    StoreConfigRepository,
    initialize_schema,
    open_sqlite,
)


def _seed_store_and_inquiry(
    conn: sqlite3.Connection, clock: ManualClock, *, inquiry_id: str = "inq_1"
) -> None:
    now = clock.now_iso()
    StoreConfigRepository(conn).update_fields(
        {
            "shop_domain": "brand.myshopify.com",
            "ig_user_id": "ig_100",
            "slack_channel_id": "C_ALERTS",
            "founder_email": "founder@brand.test",
            "plan_tier": "paid_turnkey",
        },
        clock,
    )
    shopify = ShopifyRepository(conn)
    shopify.upsert_product(
        ShopifyProductRecord(
            product_id="gid://shopify/Product/1",
            title="Heavy Hoodie",
            handle="heavy-hoodie",
            body_html="<p>Hoodie</p>",
            product_type="hoodies",
            status="active",
            metafields_json="{}",
            published_at_utc="2025-10-01T00:00:00.000Z",
            synced_at_utc=now,
        )
    )
    shopify.upsert_variant(
        ShopifyVariantRecord(
            variant_id="gid://shopify/ProductVariant/101",
            numeric_variant_id="101",
            product_id="gid://shopify/Product/1",
            sku="HOOD-L",
            size_label="L",
            price_cents=9000,
            unit_cost_cents=3000,
            available_qty=8,
            synced_at_utc=now,
        )
    )
    SizingInquiryRepository(conn).create_size_table(
        SkuSizeTableRecord(
            size_table_id="st_1",
            product_id="gid://shopify/Product/1",
            version=1,
            status="approved",
            source_kind="manual_text",
            fit_notes="boxy",
            measurements_json=json.dumps({"L": {"chest_cm": 61.0}}),
            ig_media_ids_json="[]",
            approved_by="founder",
            approved_at_utc=now,
            created_at_utc=now,
        )
    )
    SizingInquiryRepository(conn).create_inquiry(
        IgInquiryRecord(
            inquiry_id=inquiry_id,
            external_event_id="evt_ig_1",
            source_kind="dm",
            ig_media_id=None,
            product_id="gid://shopify/Product/1",
            sender_igsid_hash="hash_shopper",
            sender_reply_target_id="igsid_999",
            coalesced_text="I am 5'11 180lbs, M or L?",
            status="awaiting_agent",
            status_reason=None,
            session_epoch=0,
            idempotency_key=None,
            recommended_size=None,
            variant_id=None,
            reply_text=None,
            cart_permalink=None,
            attribution_token=None,
            received_at_utc=now,
            first_received_at_utc=now,
            debounce_until_utc=None,
            dispatched_at_utc=None,
        )
    )


async def test_gorgias_takeover_blocks_meta_and_preserves_quota_and_replay(tmp_path: Path) -> None:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "gorgias_e2e.sqlite")
    initialize_schema(conn, clock)
    _seed_store_and_inquiry(conn, clock)
    calls: list[tuple[str, str]] = []

    def route(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        if "/gorgias/" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": 701,
                            "external_id": "tovara:inq_1",
                            "status": "OPEN",
                            "tags": ["tovara-bot"],
                            "messages": [{"from_agent": True, "body_text": "Human rep here"}],
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"id": "meta_msg_1"})

    settings = TovaraSettings(
        data_dir=tmp_path,
        gateway_base_url="http://gateway.test/v1/gateway",
        connector_ids={"meta": "conn_m", "gorgias": "conn_g"},
    )
    facade = McpCoreFacade(conn, settings, clock, http_transport=httpx.MockTransport(route))
    try:
        with pytest.raises(PolicyRejectionError) as caught:
            await facade.send_ig_sizing_reply(
                inquiry_id="inq_1",
                idempotency_key="idem_1",
                recommended_size="L",
                variant_id="gid://shopify/ProductVariant/101",
                cited_measurements_cm={"chest_cm": 61.0},
                reply_text="Go with L (chest 61 cm).",
            )
        assert caught.value.code == "HUMAN_AGENT_TAKEOVER"
        assert not any("/meta/" in url for _, url in calls)
        assert StoreConfigRepository(conn).get().replies_used_this_period == 0
        updated = SizingInquiryRepository(conn).get_inquiry("inq_1")
        assert updated is not None and updated.status == "escalated"
        assert updated.status_reason == "gorgias_human_takeover"
        audits = EventsOutboxRepository(conn).list_audit_logs()
        assert any(
            a.action == "gorgias_human_takeover" and "701" in a.metadata_json for a in audits
        )
    finally:
        await facade.aclose()
        conn.close()


async def test_gorgias_takeover_503_fails_closed_and_ignores_bot_and_closed_tickets(
    tmp_path: Path,
) -> None:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "gorgias_503.sqlite")
    initialize_schema(conn, clock)
    _seed_store_and_inquiry(conn, clock)
    mode = {"gorgias_fail": True}
    calls: list[str] = []

    def route(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "/gorgias/" in str(request.url):
            if mode["gorgias_fail"]:
                return httpx.Response(503, json={"error": "down"})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": 11,
                            "external_id": "tovara:inq_1",
                            "status": "closed",
                            "assignee_user": {"id": 9},
                        },
                        {
                            "id": 12,
                            "external_id": "tovara:inq_1",
                            "status": "open",
                            "messages": [{"from_agent": True, "meta": {"tovara_bot": True}}],
                        },
                    ]
                },
            )
        return httpx.Response(200, json={"message_id": "mid_ok"})

    settings = TovaraSettings(
        data_dir=tmp_path,
        gateway_base_url="http://gateway.test/v1/gateway",
        connector_ids={"meta": "conn_m", "gorgias": "conn_g"},
    )
    facade = McpCoreFacade(conn, settings, clock, http_transport=httpx.MockTransport(route))
    try:
        with pytest.raises(PolicyRejectionError) as caught:
            await facade.send_ig_sizing_reply(
                inquiry_id="inq_1",
                idempotency_key="idem_2",
                recommended_size="L",
                variant_id="gid://shopify/ProductVariant/101",
                cited_measurements_cm={"chest_cm": 61.0},
                reply_text="Go with L (chest 61 cm).",
            )
        assert caught.value.code == "GORGIAS_TAKEOVER_CHECK_FAILED"
        assert not any("/meta/" in url for url in calls)
        assert StoreConfigRepository(conn).get().replies_used_this_period == 0

        mode["gorgias_fail"] = False
        sent = await facade.send_ig_sizing_reply(
            inquiry_id="inq_1",
            idempotency_key="idem_2",
            recommended_size="L",
            variant_id="gid://shopify/ProductVariant/101",
            cited_measurements_cm={"chest_cm": 61.0},
            reply_text="Go with L (chest 61 cm).",
        )
        assert sent["outcome"] == "success"
        pre_replay_calls = len(calls)
        replayed = await facade.send_ig_sizing_reply(
            inquiry_id="inq_1",
            idempotency_key="idem_2",
            recommended_size="L",
            variant_id="gid://shopify/ProductVariant/101",
            cited_measurements_cm={"chest_cm": 61.0},
            reply_text="Go with L (chest 61 cm).",
        )
        assert replayed["outcome"] == "idempotent_replay"
        assert len(calls) == pre_replay_calls

        mode["gorgias_fail"] = True
        with pytest.raises(PolicyRejectionError) as conflict:
            await facade.send_ig_sizing_reply(
                inquiry_id="inq_1",
                idempotency_key="idem_other",
                recommended_size="L",
                variant_id="gid://shopify/ProductVariant/101",
                cited_measurements_cm={"chest_cm": 61.0},
                reply_text="Go with L (chest 61 cm).",
            )
        assert conflict.value.code == "INVALID_INQUIRY_STATUS"
        reloaded = SizingInquiryRepository(conn).get_inquiry("inq_1")
        assert reloaded is not None and reloaded.status == "replied"
    finally:
        await facade.aclose()
        conn.close()


async def test_escalate_inquiry_redacts_gorgias_and_survives_gorgias_500(tmp_path: Path) -> None:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "gorgias_esc.sqlite")
    initialize_schema(conn, clock)
    _seed_store_and_inquiry(conn, clock)
    gorgias_bodies: list[dict[str, Any]] = []
    fail_gorgias = {"flag": False}

    def route(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/slack/" in url:
            return httpx.Response(200, json={"ok": True, "ts": "1"})
        if "/resend/" in url:
            return httpx.Response(200, json={"id": "email_1"})
        if "/gorgias/" in url:
            if fail_gorgias["flag"]:
                return httpx.Response(500, json={"error": "boom"})
            if request.method == "GET":
                return httpx.Response(200, json={"data": []})
            gorgias_bodies.append(json.loads(request.content))
            return httpx.Response(200, json={"data": {"id": 55}})
        return httpx.Response(404, json={})

    settings = TovaraSettings(
        data_dir=tmp_path,
        gateway_base_url="http://gateway.test/v1/gateway",
        connector_ids={"slack": "c_s", "resend": "c_r", "gorgias": "c_g"},
    )
    facade = McpCoreFacade(conn, settings, clock, http_transport=httpx.MockTransport(route))
    try:
        res = await facade.escalate_ig_inquiry(
            "inq_1",
            "refund/cancel?",
            "Shopper jane@example.com sent Authorization: Bearer tok_secret_99",
        )
        assert res["gorgias_sent"] is True
        assert res["gorgias_ticket_id"] == "55"
        assert res["slack_sent"] is True and res["email_sent"] is True
        body_text = gorgias_bodies[0]["messages"][0]["body_text"]
        assert "jane@example.com" not in body_text
        assert "tok_secret_99" not in body_text
        assert gorgias_bodies[0]["channel"] == "instagram-direct-message"
        assert gorgias_bodies[0]["via"] == "api"
        assert gorgias_bodies[0]["status"] == "open"
        assert gorgias_bodies[0]["messages"][0]["sender"] == {"id": "igsid_999", "name": "ig:inq_1"}
        assert "tovara-reason:refund-cancel" in {tag["name"] for tag in gorgias_bodies[0]["tags"]}

        fail_gorgias["flag"] = True
        res2 = await facade.escalate_ig_inquiry("inq_1", "defect", "torn seam")
        assert res2["gorgias_sent"] is False
        assert res2["slack_sent"] is True and res2["email_sent"] is True
        assert any(err.startswith("gorgias:") for err in res2["notification_errors"])
    finally:
        await facade.aclose()
        conn.close()


async def test_klaviyo_outbox_e2e_handles_202_204_and_503_retry(tmp_path: Path) -> None:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "klaviyo_e2e.sqlite")
    initialize_schema(conn, clock)
    now = clock.now_iso()
    shopify = ShopifyRepository(conn)
    for idx, total in ((1, 20000), (2, 20000)):
        shopify.upsert_order(
            ShopifyOrderRecord(
                order_id=f"ord_vip_{idx}",
                order_name=f"#200{idx}",
                customer_hash="vip_hash",
                customer_external_id="4200",
                financial_status="paid",
                fulfillment_status="fulfilled",
                total_cents=total,
                cart_agent_ref=None,
                cancelled_at_utc=None,
                created_at_utc="2025-11-01T00:00:00.000Z",
                synced_at_utc=now,
            )
        )
    shopify.upsert_refund(
        ShopifyRefundRecord(
            refund_id="ref_vip_1",
            order_id="ord_vip_1",
            line_item_id=None,
            quantity=1,
            refund_amount_cents=20000,
            reason_code=None,
            created_at_utc="2025-11-10T00:00:00.000Z",
        )
    )
    shopify.upsert_refund(
        ShopifyRefundRecord(
            refund_id="ref_vip_2",
            order_id="ord_vip_2",
            line_item_id=None,
            quantity=1,
            refund_amount_cents=10000,
            reason_code=None,
            created_at_utc="2025-11-12T00:00:00.000Z",
        )
    )
    shopify.upsert_order(
        ShopifyOrderRecord(
            order_id="ord_stalled",
            order_name="#3001",
            customer_hash="stalled_hash",
            customer_external_id=None,
            financial_status="paid",
            fulfillment_status="unfulfilled",
            total_cents=18500,
            cart_agent_ref=None,
            cancelled_at_utc=None,
            created_at_utc="2025-12-20T00:00:00.000Z",
            synced_at_utc=now,
        )
    )
    shopify.upsert_fulfillment(
        ShopifyFulfillmentRecord(
            fulfillment_id="ful_stall",
            order_id="ord_stalled",
            carrier="UPS",
            shipment_status="in_transit",
            in_transit_at_utc="2025-12-21T00:00:00.000Z",
            last_scan_at_utc="2025-12-22T00:00:00.000Z",
            delivered_at_utc=None,
            created_at_utc="2025-12-21T00:00:00.000Z",
        )
    )
    requests: list[tuple[str, dict[str, Any]]] = []
    fail_klaviyo = {"flag": True}

    def route(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        requests.append((request.url.raw_path.decode("ascii"), body))
        if fail_klaviyo["flag"]:
            return httpx.Response(503, json={"error": "temporary"})
        if request.url.path.endswith("profile-import/"):
            return httpx.Response(200, json={"data": {"id": "prof_4200"}})
        if request.url.path.endswith("relationships/profiles/"):
            return httpx.Response(204)
        return httpx.Response(202)

    settings = TovaraSettings(
        data_dir=tmp_path,
        gateway_base_url="http://gateway.test/v1/gateway",
        connector_ids={"klaviyo": "conn_k"},
        klaviyo_fake_vip_list_id="LIST/99",
    )
    transport = httpx.MockTransport(route)
    facade = McpCoreFacade(conn, settings, clock, http_transport=transport)
    runner = OutboxRunner(
        conn,
        settings,
        clock,
        gateway_client=SpritesGatewayClient(
            settings, clock=clock, transport=transport, max_attempts=1
        ),
        event_service=facade.event_service,
    )
    try:
        xray = await facade.run_margin_xray(emit_alert=True)
        assert xray["klaviyo_jobs_enqueued"] == 2
        assert requests == []
        assert EventsOutboxRepository(conn).get_latest_xray_run() is not None

        await runner.drain()
        assert EventsOutboxRepository(conn).get_latest_xray_run() is not None

        fail_klaviyo["flag"] = False
        clock.advance(60)
        processed = await runner.drain()
        assert processed >= 2
        paths = [path for path, _ in requests]
        assert any("lists/LIST%2F99/relationships/profiles/" in p for p in paths)
        event_bodies = [body for path, body in requests if path.endswith("api/events/")]
        delay_event = next(
            b
            for b in event_bodies
            if b["data"]["attributes"]["metric"]["data"]["attributes"]["name"]
            == "Tovara Shipping Delay Alert"
        )
        assert delay_event["data"]["attributes"]["value"] == 185.0
        assert delay_event["data"]["attributes"]["profile"]["data"]["attributes"][
            "external_id"
        ] == ("stalled_hash")
        vip_event = next(
            b
            for b in event_bodies
            if b["data"]["attributes"]["metric"]["data"]["attributes"]["name"]
            == "Tovara Fake VIP Flagged"
        )
        assert vip_event["data"]["attributes"]["profile"]["data"]["attributes"]["external_id"] == (
            "4200"
        )
        audits = EventsOutboxRepository(conn).list_audit_logs()
        assert any(a.action == "klaviyo_sync" and a.outcome == "completed" for a in audits)
    finally:
        await runner.aclose()
        await facade.aclose()
        conn.close()


async def test_loop_returns_integer_ids_pagination_and_bracketed_line_resolution(
    tmp_path: Path,
) -> None:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "returns_e2e.sqlite")
    initialize_schema(conn, clock)
    now = clock.now_iso()
    shopify = ShopifyRepository(conn)
    shopify.upsert_product(
        ShopifyProductRecord(
            product_id="gid://shopify/Product/77",
            title="Boxy Tee",
            handle="boxy-tee",
            body_html="",
            product_type="tees",
            status="active",
            metafields_json="{}",
            published_at_utc="2025-10-01T00:00:00.000Z",
            synced_at_utc=now,
        )
    )
    shopify.upsert_order(
        ShopifyOrderRecord(
            order_id="gid://shopify/Order/500",
            order_name="#500",
            customer_hash="cust_1",
            customer_external_id="88",
            financial_status="paid",
            fulfillment_status="fulfilled",
            total_cents=12000,
            cart_agent_ref=None,
            cancelled_at_utc=None,
            created_at_utc="2025-11-01T00:00:00.000Z",
            synced_at_utc=now,
        )
    )
    shopify.upsert_order_item(
        ShopifyOrderItemRecord(
            line_item_id="gid://shopify/LineItem/10",
            order_id="gid://shopify/Order/500",
            product_id="gid://shopify/Product/77",
            variant_id="gid://shopify/ProductVariant/201",
            size_label="M",
            quantity=1,
            unit_price_cents=6000,
        )
    )
    shopify.upsert_order_item(
        ShopifyOrderItemRecord(
            line_item_id="gid://shopify/LineItem/11",
            order_id="gid://shopify/Order/500",
            product_id="gid://shopify/Product/77",
            variant_id="gid://shopify/ProductVariant/202",
            size_label="XL",
            quantity=1,
            unit_price_cents=6000,
        )
    )
    pages_hit: list[str] = []

    def route(request: httpx.Request) -> httpx.Response:
        pages_hit.append(str(request.url))
        if "page=1" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "nextPageUrl": "https://api.loopreturns.com/api/v1/warehouse/return/list?page=2&paginate=true",
                    "returns": [
                        {
                            "id": 9001,
                            "order_id": 500,
                            "line_items": [
                                {
                                    "product_id": 77,
                                    "variant_id": 202,
                                    "return_reason": "Had to size down - too loose",
                                    "outcome": "exchange",
                                    "quantity": 1,
                                }
                            ],
                        }
                    ],
                },
            )
        return httpx.Response(200, json={"has_more": False, "returns": []})

    settings = TovaraSettings(
        data_dir=tmp_path,
        gateway_base_url="http://gateway.test/v1/gateway",
        connector_ids={"loop_returns": "conn_loop"},
        returns_sync_page_limit=3,
    )
    client = SpritesGatewayClient(settings, clock=clock, transport=httpx.MockTransport(route))
    try:
        payloads = await fetch_return_payloads(
            ReturnsGatewayAdapter(client), lookback_days=30, max_pages=3
        )
        assert len(pages_hit) == 2
        assert all("/loop_returns/conn_loop/" in url for url in pages_hit)
        assert "paginate=true" in pages_hit[0] and "pageSize=100" in pages_hit[0]
        assert "from=2025-12-02%2000%3A00%3A00" in pages_hit[0]
        assert "to=2026-01-01%2000%3A00%3A00" in pages_hit[0]
        assert "page=2&paginate=true" in pages_hit[1]
        assert apply_return_reason_sync(conn, clock, payloads) == 1
        assert apply_return_reason_sync(conn, clock, payloads) == 1
        rows = ReturnReasonRepository(conn).list_return_reasons()
        assert len(rows) == 1
        assert rows[0].order_id == "gid://shopify/Order/500"
        assert rows[0].variant_id == "gid://shopify/ProductVariant/202"
        assert rows[0].line_item_id == "gid://shopify/LineItem/11"
        assert rows[0].fit_category == "too_large"
        assert rows[0].outcome == "exchange"
        assert shopify.list_refunds() == []
    finally:
        await client.aclose()
        conn.close()


async def test_redo_v22_store_scoped_pagination_and_nested_reason_payload(
    tmp_path: Path,
) -> None:
    requests: list[httpx.Request] = []

    async def route(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.params.get("after") == "cur_2":
            return httpx.Response(200, json={"data": [], "pageInfo": {"hasNextPage": False}})
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "order": {"id": "500", "name": "#500"},
                        "return": {
                            "id": "redo_1",
                            "order": None,
                            "items": [
                                {
                                    "id": "item_1",
                                    "sku": "TEE-M",
                                    "quantity": 1,
                                    "reason": {"id": "reason_99", "text": "Too small"},
                                }
                            ],
                        },
                    }
                ],
                "pageInfo": {"hasNextPage": True, "endCursor": "cur_2"},
            },
        )

    settings = TovaraSettings(
        gateway_base_url="http://gateway.test/v1/gateway",
        connector_ids={"redo": "conn_r"},
        redo_store_id="store_42",
    )
    client = SpritesGatewayClient(settings, transport=httpx.MockTransport(route))
    try:
        payloads = await fetch_return_payloads(
            ReturnsGatewayAdapter(client), lookback_days=30, max_pages=3
        )
        assert len(payloads) == 2
        assert requests[0].url.path.endswith("/redo/conn_r/v2.2/stores/store_42/returns")
        assert requests[0].url.params["limit"] == "100"
        assert requests[1].url.params["after"] == "cur_2"
        entry = payloads[0][1]["data"][0]
        from tovara_core.returns.parser import extract_reason_rows

        rows = extract_reason_rows(entry)
        assert rows[0]["id"] == "item_1"
        assert rows[0]["return_reason"] == "Too small"
        conn = open_sqlite(tmp_path / "redo_nested.sqlite")
        clock = ManualClock()
        initialize_schema(conn, clock)
        try:
            assert apply_return_reason_sync(conn, clock, payloads) == 1
            saved = ReturnReasonRepository(conn).list_return_reasons()
            assert saved[0].external_return_id == "redo_1"
            assert saved[0].order_name == "#500"
            assert saved[0].raw_reason == "Too small"
            assert saved[0].fit_category == "too_small"
        finally:
            conn.close()
    finally:
        await client.aclose()


def test_classifier_fit_directions_settings_and_header_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert classify_return_reason("Had to size up") == "too_small"
    assert classify_return_reason("Had to size down") == "too_large"
    assert classify_return_reason("Too big and loose") == "too_large"
    assert classify_return_reason("These shorts didn't fit") == "poor_fit"
    assert "x-authorization" not in sanitize_headers({"X-Authorization": "secret", "Accept": "*"})

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("KLAVIYO_FAKE_VIP_LIST_ID", "   ")
    loaded = load_settings()
    assert loaded.klaviyo_fake_vip_list_id is None


def test_apply_shopify_order_persists_customer_external_id(tmp_path: Path) -> None:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "order_apply.sqlite")
    initialize_schema(conn, clock)
    try:
        apply_shopify_order(
            conn,
            TovaraSettings(data_dir=tmp_path),
            clock,
            {"order_id": "gid://shopify/Order/9"},
            {
                "id": "gid://shopify/Order/9",
                "name": "#1009",
                "customer": {"id": "gid://shopify/Customer/777"},
                "displayFinancialStatus": "PAID",
                "displayFulfillmentStatus": "UNFULFILLED",
                "totalPriceSet": {"shopMoney": {"amount": "45.00"}},
                "createdAt": clock.now_iso(),
            },
        )
        saved = ShopifyRepository(conn).get_order("gid://shopify/Order/9")
        assert saved is not None and saved.customer_external_id == "777"
    finally:
        conn.close()


async def test_gorgias_adapter_checks_broad_open_tickets_after_unassigned_external_match() -> None:
    calls: list[str] = []

    def route(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "external_id=" in str(request.url):
            return httpx.Response(
                200,
                json={"data": [{"id": 1, "external_id": "tovara:inq_1", "status": "open"}]},
            )
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": 99,
                        "customer_id": "igsid_999",
                        "status": "open",
                        "tags": [{"name": "human-takeover"}],
                    }
                ]
            },
        )

    settings = TovaraSettings(
        gateway_base_url="http://gateway.test/v1/gateway",
        connector_ids={"gorgias": "conn_g"},
    )
    client = SpritesGatewayClient(settings, transport=httpx.MockTransport(route), max_attempts=1)
    try:
        inquiry = IgInquiryRecord(
            inquiry_id="inq_1",
            external_event_id="evt_1",
            source_kind="dm",
            ig_media_id=None,
            product_id=None,
            sender_igsid_hash=None,
            sender_reply_target_id="igsid_999",
            coalesced_text="fit?",
            status="awaiting_agent",
            status_reason=None,
            session_epoch=0,
            idempotency_key=None,
            recommended_size=None,
            variant_id=None,
            reply_text=None,
            cart_permalink=None,
            attribution_token=None,
            received_at_utc="2026-12-31T00:00:00.000Z",
            first_received_at_utc="2026-12-31T00:00:00.000Z",
            debounce_until_utc=None,
            dispatched_at_utc=None,
        )
        assert await GorgiasGatewayAdapter(client).check_human_takeover(inquiry) == (True, "99")
        assert len(calls) == 2
        assert all("status=open" in url for url in calls)
    finally:
        await client.aclose()


async def test_klaviyo_adapter_accepts_202_and_204_empty_bodies() -> None:
    def route(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("relationships/profiles/"):
            return httpx.Response(204)
        return httpx.Response(202)

    settings = TovaraSettings(
        gateway_base_url="http://gateway.test/v1/gateway",
        connector_ids={"klaviyo": "conn_k"},
    )
    client = SpritesGatewayClient(settings, transport=httpx.MockTransport(route), max_attempts=1)
    adapter = KlaviyoGatewayAdapter(client)
    try:
        await adapter.add_profile_to_list(list_id="list_abc", profile_id="prof_1")
        await adapter.track_event(
            metric_name="Tovara Shipping Delay Alert",
            external_id="42",
            unique_id="u1",
            occurred_at_utc="2026-12-31T00:00:00.000Z",
            properties={"order_id": "o1"},
            value=99.5,
        )
    finally:
        await client.aclose()
