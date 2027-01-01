"""Integration tests for /connect, /actions/{token}, and /status."""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import FastAPI
from services.mcp_api.auth import hash_capability_token
from services.mcp_api.connect_session import configured_connectors
from services.mcp_api.main import create_sprite_app
from services.mock_meta.main import create_mock_meta_app
from services.mock_meta.store import MockMetaStore

from tests.clock import ManualClock
from tovara_core.actions import ActionTokenService
from tovara_core.settings import ConnectorBinding, TovaraSettings
from tovara_core.sizing import SizingTableService
from tovara_core.storage import (
    EventsOutboxRepository,
    ShopifyProductRecord,
    ShopifyRepository,
    SizingInquiryRepository,
    StoreConfigRepository,
    initialize_schema,
    open_sqlite,
)

_BOOTSTRAP_TOKEN = f"boot_{secrets.token_hex(8)}"
_OLD_MCP_TOKEN = f"mcp_old_{secrets.token_hex(8)}"
_WRONG_BOOTSTRAP_TOKEN = f"boot_wrong_{secrets.token_hex(8)}"
_STRICT_CSP = "default-src 'self'; style-src 'self'; frame-ancestors 'none'"
_CONNECTOR_IDS = {
    "shopify": "conn_shopify_id",
    "meta": "conn_meta_id",
    "slack": "conn_slack_id",
    "stripe": "conn_stripe_id",
    "resend": "conn_resend_id",
}
_PROTOCOL_VERSION = "2025-06-18"


def test_configured_connectors_recognizes_structured_and_legacy_stripe_bindings(
    tmp_path: Path,
) -> None:
    settings = TovaraSettings(
        data_dir=tmp_path,
        connector_bindings={
            "meta": ConnectorBinding(provider="custom_api", connection_id="conn_meta")
        },
        connector_ids={"custom_api": "conn_stripe"},
        stripe_provider="custom_api",
    )
    conn = open_sqlite(tmp_path / "connectors.sqlite")
    initialize_schema(conn, ManualClock(), settings=settings)
    try:
        store = StoreConfigRepository(conn).get()
        configured = configured_connectors(settings, store)

        assert configured["meta"] is True
        assert configured["stripe"] is True
    finally:
        conn.close()


def test_configured_connectors_exposes_optional_phase_six_bindings(tmp_path: Path) -> None:
    settings = TovaraSettings(
        data_dir=tmp_path,
        connector_bindings={
            "gorgias": ConnectorBinding(provider="custom_api", connection_id="conn_gorgias")
        },
    )
    conn = open_sqlite(tmp_path / "optional-connectors.sqlite")
    initialize_schema(conn, ManualClock(), settings=settings)
    try:
        configured = configured_connectors(settings, StoreConfigRepository(conn).get())
        assert configured["gorgias"] is True
        assert configured["klaviyo"] is False
        assert configured["loop_returns"] is False
        assert configured["redo"] is False
    finally:
        conn.close()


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


class MockMetaBridgeTransport(httpx.AsyncBaseTransport):
    """Forward Sprite gateway meta calls to the mock Meta ASGI app."""

    def __init__(self, meta_app: FastAPI) -> None:
        self._meta_app = meta_app
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = await request.aread()
        path = request.url.path
        prefix = "/v1/gateway/meta/conn_meta_id/"
        assert path.startswith(prefix), path
        suffix = path[len(prefix) :]
        query = request.url.query.decode("utf-8") if request.url.query else ""
        downstream_url = f"http://mock-meta/{suffix}" + (f"?{query}" if query else "")
        downstream = httpx.Request(
            request.method,
            downstream_url,
            headers={"content-type": request.headers.get("content-type", "application/json")},
            content=body,
        )
        meta_transport = httpx.ASGITransport(app=self._meta_app)
        response = await meta_transport.handle_async_request(downstream)
        content = await response.aread()
        return httpx.Response(
            status_code=response.status_code,
            headers=dict(response.headers),
            content=content,
            request=request,
        )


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


@asynccontextmanager
async def _client(
    app: FastAPI, *, base_url: str = "http://testserver"
) -> AsyncGenerator[httpx.AsyncClient, None]:
    transport = httpx.ASGITransport(app=app)
    async with (
        _mcp_lifespan(app),
        httpx.AsyncClient(transport=transport, base_url=base_url) as client,
    ):
        yield client


def _conn(app: FastAPI) -> sqlite3.Connection:
    conn: Any = app.state.conn
    return cast(sqlite3.Connection, conn)


def _make_app(
    tmp_path: Path,
    responder: Callable[[httpx.Request], httpx.Response],
    *,
    app_env: Literal["local", "staging", "production"] = "local",
    public_base_url: str = "http://localhost:8080",
) -> AppEnv:
    clock = ManualClock()
    settings = TovaraSettings(
        data_dir=tmp_path / "data",
        gateway_base_url="http://sprite.internal/v1/gateway",
        connector_ids=dict(_CONNECTOR_IDS),
        app_env=app_env,
        public_base_url=public_base_url,
        bootstrap_token=_BOOTSTRAP_TOKEN,
    )
    recorder = GatewayRecorder(responder)
    app = create_sprite_app(
        settings,
        clock,
        http_transport=httpx.MockTransport(recorder.respond),
    )
    StoreConfigRepository(_conn(app)).update_fields(
        {
            "shop_domain": "shop.example.com",
            "mcp_bearer_token_hash": hash_capability_token(_OLD_MCP_TOKEN),
        },
        clock,
    )
    return AppEnv(app=app, clock=clock, recorder=recorder)


async def _claim_admin(client: httpx.AsyncClient, token: str = _BOOTSTRAP_TOKEN) -> httpx.Response:
    return await client.post("/connect/claim", data={"bootstrap_token": token})


def _assert_html_security_headers(response: httpx.Response) -> None:
    assert "text/html" in response.headers.get("content-type", "")
    assert response.headers.get("referrer-policy") == "no-referrer"
    assert response.headers.get("x-content-type-options") == "nosniff"
    csp = response.headers.get("content-security-policy", "")
    assert csp == _STRICT_CSP
    assert "unsafe-inline" not in csp


def _mcp_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "mcp-protocol-version": _PROTOCOL_VERSION,
    }


def _init_body() -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": _PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "tovara-tests", "version": "0.1"},
        },
    }


def _seed_draft_table(conn: sqlite3.Connection, clock: ManualClock) -> str:
    synced = clock.now_iso()
    ShopifyRepository(conn).upsert_product(
        ShopifyProductRecord(
            product_id="prod_1",
            title="Boxy Hoodie",
            handle="boxy-hoodie",
            body_html=None,
            product_type="hoodies",
            status="active",
            metafields_json="{}",
            published_at_utc=synced,
            synced_at_utc=synced,
        )
    )
    table = SizingTableService(conn, clock).extract_draft(
        "prod_1", raw_techpack_text="S: chest 55 cm\nM: chest 58 cm\nL: chest 61 cm"
    )
    return table.size_table_id


async def test_bootstrap_cookie_and_dashboard_without_secrets(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    try:
        async with _client(env.app) as client:
            query_claim = await client.get("/connect", params={"bootstrap_token": _BOOTSTRAP_TOKEN})
            assert query_claim.status_code == 401
            _assert_html_security_headers(query_claim)
            assert '<form method="post" action="/connect/claim">' in query_claim.text
            post_query_only = await client.post(
                "/connect/claim", params={"bootstrap_token": _BOOTSTRAP_TOKEN}
            )
            assert post_query_only.status_code == 401
            _assert_html_security_headers(post_query_only)
            initial = StoreConfigRepository(conn).get()
            assert initial.bootstrap_claimed == 0
            assert initial.admin_session_secret_hash is None

            bad = await client.post(
                "/connect/claim", data={"bootstrap_token": _WRONG_BOOTSTRAP_TOKEN}
            )
            assert bad.status_code == 401
            _assert_html_security_headers(bad)

            missing = await client.get("/connect")
            assert missing.status_code == 401
            _assert_html_security_headers(missing)

            good = await _claim_admin(client)
            assert good.status_code == 200
            _assert_html_security_headers(good)
            set_cookie = good.headers.get("set-cookie", "")
            assert "tovara_admin_dev=" in set_cookie
            assert "httponly" in set_cookie.lower()
            assert "samesite=lax" in set_cookie.lower()
            assert "secure" not in set_cookie.lower()

            raw_admin = good.cookies.get("tovara_admin_dev")
            assert raw_admin is not None
            stored = StoreConfigRepository(conn).get()
            assert stored.bootstrap_claimed == 1
            assert stored.admin_session_secret_hash == hash_capability_token(raw_admin)
            assert stored.admin_session_secret_hash != raw_admin

            assert "Connector health" in good.text
            assert "shopify: configured" in good.text
            assert "stripe: configured" in good.text
            assert "llm: missing" in good.text
            assert "Plan tier: free_byo_ai" in good.text
            assert "Outbound replies: active" in good.text
            assert "Replies used: 0 / 25" in good.text

            assert _BOOTSTRAP_TOKEN not in good.text
            assert _OLD_MCP_TOKEN not in good.text
            assert raw_admin not in good.text
            assert str(stored.admin_session_secret_hash) not in good.text
            for connector_id in _CONNECTOR_IDS.values():
                assert connector_id not in good.text

            replay = await _claim_admin(client)
            assert replay.status_code == 409
            _assert_html_security_headers(replay)
            assert "Bootstrap token already claimed" in replay.text
            assert StoreConfigRepository(conn).get().admin_session_secret_hash == (
                stored.admin_session_secret_hash
            )

            dashboard = await client.get("/connect")
            assert dashboard.status_code == 200
            _assert_html_security_headers(dashboard)
    finally:
        await _close_app(env.app)


async def test_production_admin_cookie_uses_host_prefix_and_secure(tmp_path: Path) -> None:
    settings = TovaraSettings(
        data_dir=tmp_path / "data",
        gateway_base_url="http://sprite.internal/v1/gateway",
        connector_ids=dict(_CONNECTOR_IDS),
        app_env="production",
        public_base_url="https://sprite.example.test",
        bootstrap_token=f"  {_BOOTSTRAP_TOKEN}\n",
    )
    app = create_sprite_app(
        settings,
        ManualClock(),
        http_transport=httpx.MockTransport(lambda request: httpx.Response(500)),
    )
    try:
        async with _client(app, base_url="https://testserver") as client:
            query_claim = await client.get("/connect", params={"bootstrap_token": _BOOTSTRAP_TOKEN})
            assert query_claim.status_code == 401
            response = await _claim_admin(client)
            assert response.status_code == 200
            _assert_html_security_headers(response)
            set_cookie = response.headers.get("set-cookie", "")
            assert "__Host-tovara_admin=" in set_cookie
            assert "httponly" in set_cookie.lower()
            assert "secure" in set_cookie.lower()
            assert "samesite=lax" in set_cookie.lower()
    finally:
        await _close_app(app)


async def test_connect_mutations_require_admin_cookie(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    try:
        async with _client(env.app) as client:
            for path in (
                "/connect/rotate-mcp-token",
                "/connect/pause",
                "/connect/upgrade",
                "/connect/trigger-drop",
            ):
                response = await client.post(path, data={"paused": "true"})
                assert response.status_code == 401
                _assert_html_security_headers(response)
            assert env.recorder.requests == []
    finally:
        await _close_app(env.app)


async def test_rotate_mcp_token_updates_hash_and_mcp_auth(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    try:
        async with _client(env.app) as client:
            bootstrap = await _claim_admin(client)
            assert bootstrap.status_code == 200

            rotated = await client.post("/connect/rotate-mcp-token")
            assert rotated.status_code == 200
            _assert_html_security_headers(rotated)
            match = re.search(r"mcp_[A-Za-z0-9_-]+", rotated.text)
            assert match is not None
            new_token = match.group(0)
            assert new_token != _OLD_MCP_TOKEN
            stored = StoreConfigRepository(conn).get()
            assert stored.mcp_bearer_token_hash == hash_capability_token(new_token)

            old_response = await client.post(
                "/mcp", json=_init_body(), headers=_mcp_headers(_OLD_MCP_TOKEN)
            )
            assert old_response.status_code == 401
            new_response = await client.post(
                "/mcp", json=_init_body(), headers=_mcp_headers(new_token)
            )
            assert new_response.status_code == 200
    finally:
        await _close_app(env.app)


async def test_pause_endpoint_toggles_outbound_and_increments_epoch(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    try:
        async with _client(env.app) as client:
            bootstrap = await _claim_admin(client)
            assert bootstrap.status_code == 200

            paused = await client.post(
                "/connect/pause", data={"paused": "true", "reason": "drop pause"}
            )
            assert paused.status_code == 200
            _assert_html_security_headers(paused)
            stored = StoreConfigRepository(conn).get()
            assert stored.outbound_paused == 1
            assert stored.pause_reason == "drop pause"
            assert stored.session_epoch == 1

            resumed = await client.post(
                "/connect/pause", json={"paused": False, "reason": "resume"}
            )
            assert resumed.status_code == 200
            _assert_html_security_headers(resumed)
            stored = StoreConfigRepository(conn).get()
            assert stored.outbound_paused == 0
            assert stored.pause_reason is None
            assert stored.session_epoch == 1

            ones = await client.post("/connect/pause", data={"paused": "1", "reason": "again"})
            assert ones.status_code == 200
            assert StoreConfigRepository(conn).get().session_epoch == 2

            zeros = await client.post("/connect/pause", data={"paused": "0", "reason": "off"})
            assert zeros.status_code == 200
            stored = StoreConfigRepository(conn).get()
            assert stored.outbound_paused == 0
            assert stored.session_epoch == 2
    finally:
        await _close_app(env.app)


async def test_stripe_upgrade_calls_connector_and_returns_checkout_url(tmp_path: Path) -> None:
    def responder(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/v1/gateway/stripe/conn_stripe_id/v1/checkout/sessions"
        assert request.headers["content-type"].startswith("application/x-www-form-urlencoded")
        payload = parse_qs(request.content.decode())
        assert payload["mode"] == ["subscription"]
        assert payload["line_items[0][price]"] == ["price_tovara_turnkey"]
        assert payload["line_items[0][quantity]"] == ["1"]
        assert payload["metadata[store_id]"] == ["1"]
        assert payload["metadata[plan_tier]"] == ["paid_turnkey"]
        assert payload["success_url"] == ["http://localhost:8080/connect?upgrade=success"]
        assert payload["cancel_url"] == ["http://localhost:8080/connect?upgrade=cancel"]
        return httpx.Response(
            200,
            json={
                "id": "cs_test_123",
                "url": "https://checkout.stripe.test/session/cs_test_123",
            },
        )

    env = _make_app(tmp_path, responder)
    try:
        async with _client(env.app) as client:
            bootstrap = await _claim_admin(client)
            assert bootstrap.status_code == 200
            upgrade = await client.post("/connect/upgrade", data={"plan": "paid_turnkey"})
            assert upgrade.status_code == 200
            _assert_html_security_headers(upgrade)
            assert "https://checkout.stripe.test/session/cs_test_123" in upgrade.text
            assert len(env.recorder.requests) == 1
            payload = parse_qs(env.recorder.requests[0].content.decode())
            assert payload["client_reference_id"] == ["paid_turnkey"]
    finally:
        await _close_app(env.app)


async def test_stripe_upgrade_rejects_unknown_plan_and_ignores_host_header(
    tmp_path: Path,
) -> None:
    def responder(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"id": "cs_test_123", "url": "https://checkout.stripe.test/session/cs"},
        )

    env = _make_app(
        tmp_path,
        responder,
        public_base_url="https://sprite.example.test",
    )
    try:
        async with _client(env.app) as client:
            bootstrap = await _claim_admin(client)
            assert bootstrap.status_code == 200
            invalid = await client.post("/connect/upgrade", data={"plan": "price_arbitrary"})
            assert invalid.status_code == 400
            _assert_html_security_headers(invalid)
            assert "Invalid upgrade plan" in invalid.text
            assert env.recorder.requests == []

            missing = await client.post("/connect/upgrade", data={})
            assert missing.status_code == 400
            assert env.recorder.requests == []

            hostile = await client.post(
                "/connect/upgrade",
                data={"plan": "paid_turnkey"},
                headers={"Host": "attacker.example"},
            )
            assert hostile.status_code == 200
            _assert_html_security_headers(hostile)
            payload = parse_qs(env.recorder.requests[0].content.decode())
            assert payload["line_items[0][price]"] == ["price_tovara_turnkey"]
            assert payload["success_url"] == ["https://sprite.example.test/connect?upgrade=success"]
            assert payload["cancel_url"] == ["https://sprite.example.test/connect?upgrade=cancel"]
            assert "attacker.example" not in payload["success_url"][0]
    finally:
        await _close_app(env.app)


@pytest.mark.parametrize(
    "bad_url",
    ["javascript:alert(1)", "http://checkout.stripe.test/session/cs"],
)
async def test_stripe_upgrade_rejects_invalid_checkout_url_in_production(
    tmp_path: Path, bad_url: str
) -> None:
    env = _make_app(
        tmp_path,
        lambda request: httpx.Response(200, json={"id": "cs_test_123", "url": bad_url}),
        app_env="production",
        public_base_url="https://sprite.example.test",
    )
    try:
        async with _client(env.app, base_url="https://testserver") as client:
            bootstrap = await _claim_admin(client)
            assert bootstrap.status_code == 200
            upgrade = await client.post("/connect/upgrade", data={"plan": "paid_turnkey"})
            assert upgrade.status_code == 502
            _assert_html_security_headers(upgrade)
            assert bad_url not in upgrade.text
    finally:
        await _close_app(env.app)


@pytest.mark.parametrize(
    "bad_base_url",
    [
        "http://insecure.example.test",
        "https://sprite.example.test?leak=1",
        "https://sprite.example.test#frag",
    ],
)
async def test_stripe_upgrade_rejects_http_public_base_url_in_production(
    tmp_path: Path, bad_base_url: str
) -> None:
    env = _make_app(
        tmp_path,
        lambda request: httpx.Response(200, json={"id": "cs", "url": "https://checkout.test"}),
        app_env="production",
        public_base_url=bad_base_url,
    )
    try:
        async with _client(env.app, base_url="https://testserver") as client:
            bootstrap = await _claim_admin(client)
            assert bootstrap.status_code == 200
            upgrade = await client.post("/connect/upgrade", data={"plan": "paid_high_volume"})
            assert upgrade.status_code == 502
            _assert_html_security_headers(upgrade)
            assert env.recorder.requests == []
    finally:
        await _close_app(env.app)


async def test_stripe_upgrade_gateway_error_returns_502_html(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(400, json={"error": "bad"}))
    try:
        async with _client(env.app) as client:
            bootstrap = await _claim_admin(client)
            assert bootstrap.status_code == 200
            upgrade = await client.post("/connect/upgrade", data={"plan": "paid_turnkey"})
            assert upgrade.status_code == 502
            _assert_html_security_headers(upgrade)
            assert "Traceback" not in upgrade.text
    finally:
        await _close_app(env.app)


async def test_action_preview_does_not_mutate_state(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    table_id = _seed_draft_table(conn, env.clock)
    token = ActionTokenService(conn, env.clock).mint_token(
        "approve_size_table", table_id, ttl_seconds=600
    )
    try:
        async with _client(env.app) as client:
            preview = await client.get(f"/actions/{token}")
            assert preview.status_code == 200
            _assert_html_security_headers(preview)
            assert "approve_size_table" in preview.text
            assert table_id in preview.text
            assert f'<form method="post" action="/actions/{token}">' in preview.text

            table = SizingInquiryRepository(conn).get_size_table(table_id)
            assert table is not None
            assert table.status == "draft_parsed"
            assert table.approved_at_utc is None

            service = ActionTokenService(conn, env.clock)
            record = service.preview_token(token)
            assert record is not None
            assert record.consumed_at_utc is None
            row = conn.execute(
                "SELECT consumed_at_utc FROM action_tokens WHERE token_hash = ?",
                (hash_capability_token(token),),
            ).fetchone()
            assert row is not None
            assert row["consumed_at_utc"] is None
            assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0
    finally:
        await _close_app(env.app)


async def test_action_post_approves_table_and_second_post_returns_410(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    table_id = _seed_draft_table(conn, env.clock)
    token = ActionTokenService(conn, env.clock).mint_token(
        "approve_size_table", table_id, ttl_seconds=600
    )
    try:
        async with _client(env.app) as client:
            first = await client.post(f"/actions/{token}")
            assert first.status_code == 200
            _assert_html_security_headers(first)
            assert "Size table approved" in first.text
            assert token not in first.text

            table = SizingInquiryRepository(conn).get_size_table(table_id)
            assert table is not None
            assert table.status == "approved"
            assert table.approved_by == "action_link"
            assert table.approved_at_utc == env.clock.now_iso()
            row = conn.execute(
                "SELECT consumed_at_utc FROM action_tokens WHERE token_hash = ?",
                (hash_capability_token(token),),
            ).fetchone()
            assert row is not None
            assert row["consumed_at_utc"] == env.clock.now_iso()
            audit_count = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
            assert audit_count >= 2

            second = await client.post(f"/actions/{token}")
            assert second.status_code == 410
            _assert_html_security_headers(second)
            assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == audit_count

            unknown = await client.post("/actions/act_unknown")
            assert unknown.status_code == 404
            _assert_html_security_headers(unknown)
    finally:
        await _close_app(env.app)


async def test_action_expired_token_returns_410(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    table_id = _seed_draft_table(conn, env.clock)
    token = ActionTokenService(conn, env.clock).mint_token(
        "approve_size_table", table_id, ttl_seconds=60
    )
    env.clock.advance(60)
    try:
        async with _client(env.app) as client:
            response = await client.post(f"/actions/{token}")
            assert response.status_code == 410
            _assert_html_security_headers(response)
            table = SizingInquiryRepository(conn).get_size_table(table_id)
            assert table is not None
            assert table.status == "draft_parsed"
    finally:
        await _close_app(env.app)


async def test_pause_outbound_and_upgrade_turnkey_action_tokens(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    service = ActionTokenService(conn, env.clock)
    pause_token = service.mint_token("pause_outbound", "pause", ttl_seconds=600)
    resume_token = service.mint_token("pause_outbound", "resume", ttl_seconds=600)
    upgrade_token = service.mint_token("upgrade_turnkey", "store", ttl_seconds=600)
    try:
        async with _client(env.app) as client:
            paused = await client.post(f"/actions/{pause_token}")
            assert paused.status_code == 200
            _assert_html_security_headers(paused)
            stored = StoreConfigRepository(conn).get()
            assert stored.outbound_paused == 1
            assert stored.pause_reason == "action_token:pause"
            assert stored.session_epoch == 1

            resumed = await client.post(f"/actions/{resume_token}")
            assert resumed.status_code == 200
            _assert_html_security_headers(resumed)
            stored = StoreConfigRepository(conn).get()
            assert stored.outbound_paused == 0
            assert stored.pause_reason is None
            assert stored.session_epoch == 1

            upgraded = await client.post(f"/actions/{upgrade_token}")
            assert upgraded.status_code == 200
            _assert_html_security_headers(upgraded)
            assert StoreConfigRepository(conn).get().plan_tier == "paid_turnkey"
            logs = EventsOutboxRepository(conn).list_audit_logs()
            assert any(
                log.action == "upgrade_turnkey" and log.outcome == "upgraded" for log in logs
            )
    finally:
        await _close_app(env.app)


async def test_html_escaping_for_action_target_and_pause_reason(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    malicious = "<script>alert(1)</script>"
    token = ActionTokenService(conn, env.clock).mint_token(
        "approve_size_table", malicious, ttl_seconds=600
    )
    try:
        async with _client(env.app) as client:
            preview = await client.get(f"/actions/{token}")
            assert preview.status_code == 200
            _assert_html_security_headers(preview)
            assert malicious not in preview.text
            assert "&lt;script&gt;alert(1)&lt;/script&gt;" in preview.text

            bootstrap = await _claim_admin(client)
            assert bootstrap.status_code == 200
            made_pause = await client.post(
                "/connect/pause", data={"paused": "true", "reason": malicious}
            )
            assert made_pause.status_code == 200
            dashboard = await client.get("/connect")
            assert dashboard.status_code == 200
            _assert_html_security_headers(dashboard)
            assert malicious not in dashboard.text
            assert "&lt;script&gt;alert(1)&lt;/script&gt;" in dashboard.text
    finally:
        await _close_app(env.app)


async def test_action_failed_approval_rolls_back_token_consumption(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    token = ActionTokenService(conn, env.clock).mint_token(
        "approve_size_table", "st_missing", ttl_seconds=600
    )
    try:
        async with _client(env.app) as client:
            response = await client.post(f"/actions/{token}")
            assert response.status_code == 500
            _assert_html_security_headers(response)
            row = conn.execute(
                "SELECT consumed_at_utc FROM action_tokens WHERE token_hash = ?",
                (hash_capability_token(token),),
            ).fetchone()
            assert row is not None
            assert row["consumed_at_utc"] is None
            assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0
    finally:
        await _close_app(env.app)


async def test_action_unknown_type_fails_closed_without_consuming_token(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    raw_token = f"act_{secrets.token_hex(16)}"
    conn.execute("PRAGMA ignore_check_constraints = ON")
    conn.execute(
        "INSERT INTO action_tokens ("
        "token_hash, action_type, target_id, expires_at_utc, consumed_at_utc, created_at_utc"
        ") VALUES (?, 'delete_everything', 'store_config', ?, NULL, ?)",
        (
            hash_capability_token(raw_token),
            "2099-01-01T00:00:00.000Z",
            env.clock.now_iso(),
        ),
    )
    conn.execute("PRAGMA ignore_check_constraints = OFF")
    try:
        async with _client(env.app) as client:
            response = await client.post(f"/actions/{raw_token}")
            assert response.status_code == 400
            _assert_html_security_headers(response)
            row = conn.execute(
                "SELECT consumed_at_utc FROM action_tokens WHERE token_hash = ?",
                (hash_capability_token(raw_token),),
            ).fetchone()
            assert row is not None
            assert row["consumed_at_utc"] is None
    finally:
        await _close_app(env.app)


async def test_trigger_drop_returns_502_when_meta_sandbox_unavailable(tmp_path: Path) -> None:
    env = _make_app(
        tmp_path,
        lambda request: httpx.Response(404, json={"error": "not found"}),
    )
    conn = _conn(env.app)
    try:
        async with _client(env.app) as client:
            bootstrap = await _claim_admin(client)
            assert bootstrap.status_code == 200
            response = await client.post("/connect/trigger-drop")
            assert response.status_code == 502
            _assert_html_security_headers(response)
            assert "Mock Meta sandbox unavailable on the meta connector." in response.text
            assert conn.execute("SELECT COUNT(*) FROM outbox_jobs").fetchone()[0] == 0
    finally:
        await _close_app(env.app)


async def test_trigger_drop_seeds_mock_meta_and_ingests_inquiry(tmp_path: Path) -> None:
    clock = ManualClock()
    meta_store = MockMetaStore(clock=clock)
    meta_app = create_mock_meta_app(store=meta_store)
    bridge = MockMetaBridgeTransport(meta_app)
    settings = TovaraSettings(
        data_dir=tmp_path / "data",
        gateway_base_url="http://sprite.internal/v1/gateway",
        connector_ids=dict(_CONNECTOR_IDS),
        app_env="local",
        public_base_url="http://localhost:8080",
        bootstrap_token=_BOOTSTRAP_TOKEN,
    )
    app = create_sprite_app(settings, clock, http_transport=bridge)
    conn = _conn(app)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            bootstrap = await _claim_admin(client)
            assert bootstrap.status_code == 200
            response = await client.post("/connect/trigger-drop")
            assert response.status_code == 200
            _assert_html_security_headers(response)
            assert "meta_fetch_verify" in response.text
            match = re.search(r"cmt_drop_[0-9a-f]{12}", response.text)
            assert match is not None
            comment_id = match.group(0)
            state = meta_store.list_objects()
            assert comment_id in cast(dict[str, Any], state["comments"])
            job_row = conn.execute(
                "SELECT kind, payload_json FROM outbox_jobs WHERE dedupe_key = ?",
                (f"meta_fetch:comment:{comment_id}",),
            ).fetchone()
            assert job_row is not None
            assert job_row["kind"] == "meta_fetch_verify"
            assert json.loads(cast(str, job_row["payload_json"]))["comment_id"] == comment_id
            processed = await app.state.runner.drain()
            assert processed >= 1
            inquiry = SizingInquiryRepository(conn).get_inquiry_by_external_event_id(comment_id)
            assert inquiry is not None
            assert inquiry.status == "awaiting_agent"
            assert "size" in (inquiry.coalesced_text or "").lower()
    finally:
        await app.state.runner.aclose()
        await _close_app(app)


async def test_status_returns_public_fields_without_secrets(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    StoreConfigRepository(conn).update_fields(
        {
            "plan_tier": "paid_high_volume",
            "replies_used_this_period": 3,
            "monthly_reply_cap": 40,
            "connector_ids_json": '{"llm": "conn_llm_store"}',
        },
        env.clock,
    )
    try:
        async with _client(env.app) as client:
            response = await client.get("/status")
            assert response.status_code == 200
            payload = cast(dict[str, Any], response.json())
            assert payload == {
                "ok": True,
                "plan_tier": "paid_high_volume",
                "outbound_paused": False,
                "session_epoch": 0,
                "replies_used_this_period": 3,
                "monthly_reply_cap": 40,
                "connectors": {
                    "shopify": True,
                    "meta": True,
                    "slack": True,
                    "stripe": True,
                    "resend": True,
                    "llm": True,
                    "gorgias": False,
                    "klaviyo": False,
                    "loop_returns": False,
                    "redo": False,
                },
            }
            assert _BOOTSTRAP_TOKEN not in response.text
            assert _OLD_MCP_TOKEN not in response.text
            for connector_id in _CONNECTOR_IDS.values():
                assert connector_id not in response.text
            assert "conn_llm_store" not in response.text
    finally:
        await _close_app(env.app)


async def test_status_reports_configured_optional_phase6_connectors(tmp_path: Path) -> None:
    env = _make_app(tmp_path, lambda request: httpx.Response(500))
    conn = _conn(env.app)
    StoreConfigRepository(conn).update_fields(
        {
            "connector_ids_json": (
                '{"gorgias": {"provider": "custom_api", "connection_id": "conn_g"}, '
                '"klaviyo": "conn_k"}'
            )
        },
        env.clock,
    )
    try:
        async with _client(env.app) as client:
            response = await client.get("/status")
            assert response.status_code == 200
            connectors = cast(dict[str, bool], response.json()["connectors"])
            assert connectors["gorgias"] is True
            assert connectors["klaviyo"] is True
            assert connectors["loop_returns"] is False
            assert connectors["redo"] is False
            assert "conn_g" not in response.text
            assert "conn_k" not in response.text
    finally:
        await _close_app(env.app)
