"""Contract tests for optional Phase 6 commerce destination adapters."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.clock import ManualClock
from tovara_core.dispatch import PolicyRejectionError
from tovara_core.facade_gorgias import guard_gorgias_takeover
from tovara_core.facade_returns import apply_return_reason_sync
from tovara_core.facade_shopify_orders import parse_order_node
from tovara_core.gateway import (
    GorgiasGatewayAdapter,
    KlaviyoGatewayAdapter,
    ReturnsGatewayAdapter,
    SpritesGatewayClient,
)
from tovara_core.gateway.returns_adapter import ReturnProvider
from tovara_core.returns.classifier import classify_return_reason, normalize_return_outcome
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    IgInquiryRecord,
    ReturnReasonRepository,
    SizingInquiryRepository,
    initialize_schema,
    open_sqlite,
)


def _settings() -> TovaraSettings:
    return TovaraSettings(
        gateway_base_url="http://gateway.test/v1/gateway",
        connector_ids={
            "gorgias": "conn_g",
            "klaviyo": "conn_k",
            "loop_returns": "conn_loop",
            "redo": "conn_r",
        },
        redo_store_id="store_42",
    )


def _inquiry(inquiry_id: str = "i1") -> IgInquiryRecord:
    return IgInquiryRecord(
        inquiry_id=inquiry_id,
        external_event_id="evt1",
        source_kind="comment",
        ig_media_id=None,
        product_id="p1",
        sender_igsid_hash=None,
        sender_reply_target_id="comment1",
        coalesced_text="size question",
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


def test_shopify_order_parser_keeps_numeric_customer_external_id_only() -> None:
    parsed = parse_order_node(
        {
            "id": "gid://shopify/Order/7",
            "name": "#1007",
            "customer": {"id": "gid://shopify/Customer/42"},
            "createdAt": "2026-12-31T00:00:00Z",
        },
        "2026-12-31T00:00:01Z",
    )
    assert parsed is not None
    assert parsed[0].customer_external_id == "42"


async def test_gorgias_ticket_creation_is_idempotent_and_strips_auth_headers() -> None:
    requests: list[httpx.Request] = []

    async def route(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "GET":
            if len([item for item in requests if item.method == "GET"]) == 1:
                return httpx.Response(200, json={"data": []})
            return httpx.Response(200, json={"data": [{"id": 81, "external_id": "tovara:i1"}]})
        return httpx.Response(200, json={"data": {"id": 81}})

    client = SpritesGatewayClient(_settings(), transport=httpx.MockTransport(route))
    adapter = GorgiasGatewayAdapter(client)
    inquiry = _inquiry()
    try:
        created = await adapter.create_escalation_ticket(
            inquiry=inquiry, reason="fit_question", summary="Needs a sizing answer"
        )
        reused = await adapter.create_escalation_ticket(
            inquiry=inquiry, reason="fit_question", summary="Needs a sizing answer"
        )
        assert created == {"ticket_id": "81", "reused": False}
        assert reused == {"ticket_id": "81", "reused": True}
        posts = [request for request in requests if request.method == "POST"]
        assert len(posts) == 1
        payload = json.loads(posts[0].content)
        assert payload["channel"] == "instagram-comment"
        assert payload["via"] == "api"
        assert payload["status"] == "open"
        assert payload["external_id"] == "tovara:i1"
        assert {"tovara", "tovara-escalation", "tovara-inquiry:i1"}.issubset(
            {tag["name"] for tag in payload["tags"]}
        )
        message = payload["messages"][0]
        assert message["channel"] == "instagram-comment"
        assert message["via"] == "api"
        assert message["from_agent"] is False
        assert message["body_text"]
        assert message["sender"] == {"id": "comment1", "name": "ig:i1"}
        assert "authorization" not in posts[0].headers
    finally:
        await client.aclose()


async def test_gorgias_takeover_blocks_before_reply_claim(tmp_path: Path) -> None:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "takeover.sqlite")
    initialize_schema(conn, clock)
    inquiry = _inquiry()
    SizingInquiryRepository(conn).create_inquiry(inquiry)

    async def route(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": 19,
                        "external_id": "tovara:i1",
                        "status": "open",
                        "assignee_user": {"id": 7},
                    }
                ]
            },
        )

    client = SpritesGatewayClient(_settings(), transport=httpx.MockTransport(route), max_attempts=1)
    try:
        with pytest.raises(PolicyRejectionError) as caught:
            await guard_gorgias_takeover(
                conn,
                _settings(),
                clock,
                GorgiasGatewayAdapter(client),
                inquiry_id="i1",
                idempotency_key="reply-key",
            )
        assert caught.value.code == "HUMAN_AGENT_TAKEOVER"
        updated = SizingInquiryRepository(conn).get_inquiry("i1")
        assert updated is not None and updated.status == "escalated"
    finally:
        await client.aclose()
        conn.close()


async def test_klaviyo_adapter_uses_revision_header_without_auth() -> None:
    requests: list[httpx.Request] = []

    async def route(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("profile-import/"):
            return httpx.Response(200, json={"data": {"id": "profile_1"}})
        return httpx.Response(200, json={"data": {}})

    client = SpritesGatewayClient(_settings(), transport=httpx.MockTransport(route))
    adapter = KlaviyoGatewayAdapter(client)
    try:
        profile_id = await adapter.upsert_profile(
            external_id="42", properties={"tovara_fake_vip": True}
        )
        await adapter.track_event(
            metric_name="Tovara Fake VIP Flagged",
            external_id="42",
            unique_id="klaviyo:fake_vip:42:2026-12-31",
            occurred_at_utc="2026-12-31T00:00:00.000Z",
            properties={"window_date": "2026-12-31"},
        )
        await adapter.add_profile_to_list(list_id="list_1", profile_id="profile_1")
        assert profile_id == "profile_1"
        assert len(requests) == 3
        assert all(request.headers["revision"] == "2024-10-15" for request in requests)
        assert all(request.headers["accept"] == "application/vnd.api+json" for request in requests)
        assert all(
            request.headers["content-type"] == "application/vnd.api+json" for request in requests
        )
        assert all("authorization" not in request.headers for request in requests)
        assert requests[-1].url.path.endswith("lists/list_1/relationships/profiles/")
    finally:
        await client.aclose()


async def test_gorgias_adapter_detects_assigned_open_human_ticket() -> None:
    async def route(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": 19,
                        "external_id": "tovara:i1",
                        "status": "open",
                        "assignee_user": {"id": 7},
                    }
                ]
            },
        )

    client = SpritesGatewayClient(_settings(), transport=httpx.MockTransport(route), max_attempts=1)
    try:
        assert await GorgiasGatewayAdapter(client).check_human_takeover(_inquiry()) == (True, "19")
    finally:
        await client.aclose()


async def test_returns_adapter_reads_only_configured_provider() -> None:
    methods: list[str] = []

    async def route(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        return httpx.Response(200, json={"returns": []})

    client = SpritesGatewayClient(_settings(), transport=httpx.MockTransport(route))
    adapter = ReturnsGatewayAdapter(client)
    try:
        assert adapter.configured_providers() == ("loop_returns", "redo")
        await adapter.fetch_redo_returns(since_utc="2026-12-01T00:00:00Z")
        assert methods == ["GET"]
    finally:
        await client.aclose()


async def test_loop_returns_clamps_window_and_rejects_external_next_page() -> None:
    requests: list[httpx.Request] = []

    async def route(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"returns": []})

    client = SpritesGatewayClient(
        _settings(), clock=ManualClock(), transport=httpx.MockTransport(route)
    )
    adapter = ReturnsGatewayAdapter(client)
    try:
        await adapter.fetch_loop_returns(since_utc="2020-01-01T00:00:00Z")
        query = requests[0].url.params
        assert query["from"] == "2025-09-03 00:00:00"
        assert query["to"] == "2026-01-01 00:00:00"
        assert query["paginate"] == "true"
        assert query["pageSize"] == "100"
        await adapter.fetch_loop_returns(since_utc="2027-06-01 12:00:00", page_size=25)
        clamped_query = requests[1].url.params
        assert clamped_query["from"] == "2026-01-01 00:00:00"
        assert clamped_query["to"] == "2026-01-01 00:00:00"
        assert clamped_query["pageSize"] == "25"
        with pytest.raises(ValueError, match="must target api.loopreturns.com"):
            await adapter.fetch_loop_returns(
                since_utc="2025-12-01T00:00:00Z",
                next_page_url="https://attacker.example/api/v1/warehouse/return/list?page=2",
            )
        assert len(requests) == 2
    finally:
        await client.aclose()


async def test_redo_returns_raises_without_store_id() -> None:
    settings = TovaraSettings(
        gateway_base_url="http://gateway.test/v1/gateway",
        connector_ids={"redo": "conn_r"},
    )
    client = SpritesGatewayClient(
        settings, transport=httpx.MockTransport(lambda _request: httpx.Response(200, json={}))
    )
    try:
        with pytest.raises(ValueError, match="REDO_STORE_ID"):
            await ReturnsGatewayAdapter(client).fetch_redo_returns(since_utc="2026-01-01T00:00:00Z")
    finally:
        await client.aclose()


@pytest.mark.parametrize(
    ("raw_reason", "expected"),
    [
        ("Size too small", "too_small"),
        ("Runs too large / baggy", "too_large"),
        ("Ordered multiple sizes", "bracketing"),
        ("Seam defect", "quality_defect"),
        ("Changed my mind", "style_other"),
    ],
)
def test_return_reason_classification_is_deterministic(raw_reason: str, expected: str) -> None:
    assert classify_return_reason(raw_reason) == expected


def test_return_outcome_normalization_handles_store_credit() -> None:
    assert normalize_return_outcome("store credit") == "store_credit"
    assert normalize_return_outcome(None) == "unknown"


def test_loop_return_sync_persists_reason_without_refund_row(tmp_path: Path) -> None:
    conn = open_sqlite(tmp_path / "returns.sqlite")
    clock = ManualClock()
    initialize_schema(conn, clock)
    payloads: list[tuple[ReturnProvider, dict[str, Any]]] = [
        (
            "loop_returns",
            {
                "returns": [
                    {
                        "id": "return_1",
                        "order_name": "#1001",
                        "items": [
                            {
                                "sku": "HOOD-M",
                                "reason": "Size too small",
                                "outcome": "exchange",
                            }
                        ],
                    }
                ]
            },
        )
    ]
    try:
        assert apply_return_reason_sync(conn, clock, payloads) == 1
        reasons = ReturnReasonRepository(conn).list_return_reasons()
        assert len(reasons) == 1
        assert reasons[0].fit_category == "too_small"
        assert reasons[0].outcome == "exchange"
        assert conn.execute("SELECT COUNT(*) FROM shopify_refunds").fetchone()[0] == 0
    finally:
        conn.close()
