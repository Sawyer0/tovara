"""Server-rendered HTML pages and synchronous helpers for the /connect surface."""

from __future__ import annotations

import html
import json
import secrets
import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any, cast

from fastapi import Request
from fastapi.responses import HTMLResponse

from services.mcp_api.auth import hash_capability_token, verify_admin_session_cookie
from tovara_core.actions import ActionTokenRecord, ActionTokenService
from tovara_core.clock import Clock
from tovara_core.settings import TovaraSettings
from tovara_core.sizing import SizingTableService
from tovara_core.storage import (
    EventsOutboxRepository,
    SkuSizeTableRecord,
    StoreConfigRecord,
    StoreConfigRepository,
)

_PROVIDER_ORDER: tuple[str, ...] = ("shopify", "meta", "slack", "stripe", "resend", "llm")
_PAUSED_VALUES: dict[str, bool] = {
    "true": True,
    "1": True,
    "yes": True,
    "on": True,
    "false": False,
    "0": False,
    "no": False,
    "off": False,
}
ActionPreview = ActionTokenRecord | None


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _document(title: str, body: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{_escape(title)}</title></head><body><main>"
        f"<h1>{_escape(title)}</h1>{body}</main></body></html>"
    )


def render_login_page() -> str:
    body = (
        "<p>Enter the one-time bootstrap token to claim this Sprite.</p>"
        '<form method="get" action="/connect">'
        "<label>Bootstrap token "
        '<input type="password" name="bootstrap_token" autocomplete="off">'
        "</label>"
        '<button type="submit">Connect</button></form>'
    )
    return _document("Connect Tovara", body)


def render_dashboard_page(
    *,
    plan_tier: str,
    outbound_paused: bool,
    pause_reason: str | None,
    replies_used_this_period: int,
    monthly_reply_cap: int,
    connectors: Mapping[str, bool],
) -> str:
    providers = [p for p in _PROVIDER_ORDER if p in connectors]
    providers.extend(p for p in connectors if p not in _PROVIDER_ORDER)
    rows = "".join(
        f"<li>{_escape(p)}: {_escape('configured' if connectors[p] else 'missing')}</li>"
        for p in providers
    )
    reason = (
        f"<p>Pause reason: {_escape(pause_reason)}</p>"
        if pause_reason is not None and pause_reason.strip()
        else ""
    )
    state = "paused" if outbound_paused else "active"
    body = (
        f"<section><h2>Connector health</h2><ul>{rows}</ul></section>"
        f"<section><h2>Store status</h2><p>Plan tier: {_escape(plan_tier)}</p>"
        f"<p>Outbound replies: {_escape(state)}</p>{reason}"
        f"<p>Replies used: {_escape(replies_used_this_period)} / "
        f"{_escape(monthly_reply_cap)}</p></section>"
        "<section><h2>MCP bearer token</h2>"
        '<form method="post" action="/connect/rotate-mcp-token">'
        '<button type="submit">Rotate MCP token</button></form></section>'
        '<section><h2>Kill switch</h2><form method="post" action="/connect/pause">'
        '<label>Paused <input type="radio" name="paused" value="true" checked></label>'
        '<label>Resumed <input type="radio" name="paused" value="false"></label>'
        '<label>Reason <input type="text" name="reason" value="founder_control">'
        "</label>"
        '<button type="submit">Apply</button></form></section>'
        "<section><h2>Turnkey upgrade</h2>"
        '<form method="post" action="/connect/upgrade">'
        '<label>Plan <input type="text" name="plan" value="paid_turnkey"></label>'
        '<button type="submit">Start Stripe upgrade</button></form></section>'
        "<section><h2>Demo drop</h2>"
        '<form method="post" action="/connect/trigger-drop">'
        '<button type="submit">Trigger simulated IG drop rush</button>'
        "</form></section>"
    )
    return _document("Tovara Connect", body)


def render_message_page(title: str, message: str, details: Sequence[tuple[str, str]] = ()) -> str:
    items = "".join(
        f"<li><strong>{_escape(label)}:</strong> {_escape(value)}</li>" for label, value in details
    )
    body = (
        f"<p>{_escape(message)}</p>"
        + (f"<ul>{items}</ul>" if items else "")
        + '<p><a href="/connect">Back to Connect</a></p>'
    )
    return _document(title, body)


def render_checkout_page(checkout_url: str) -> str:
    url = _escape(checkout_url)
    body = (
        "<p>Stripe Checkout session created.</p>"
        f'<p><a href="{url}">Continue to Stripe Checkout</a></p>'
        f"<p>Checkout URL: {url}</p>"
    )
    return _document("Upgrade to Turnkey", body)


def render_action_preview_page(action_type: str, target_id: str, raw_token: str) -> str:
    body = (
        f"<p>Action: <strong>{_escape(action_type)}</strong></p>"
        f"<p>Target: <code>{_escape(target_id)}</code></p>"
        f'<form method="post" action="/actions/{_escape(raw_token)}">'
        '<button type="submit">Confirm action</button></form>'
    )
    return _document("Confirm action", body)


def load_store(conn: sqlite3.Connection) -> StoreConfigRecord:
    return StoreConfigRepository(conn).get()


def set_store(conn: sqlite3.Connection, clock: Clock, updates: dict[str, Any]) -> StoreConfigRecord:
    return StoreConfigRepository(conn).update_fields(updates, clock)


def preview_action_token(conn: sqlite3.Connection, clock: Clock, token: str) -> ActionPreview:
    return ActionTokenService(conn, clock).preview_token(token)


def redeem_action_token(conn: sqlite3.Connection, clock: Clock, token: str) -> ActionTokenRecord:
    return ActionTokenService(conn, clock).redeem_token(token, "action_link")


def approve_table_action(conn: sqlite3.Connection, clock: Clock, target: str) -> SkuSizeTableRecord:
    return SizingTableService(conn, clock).approve_table(target, "action_link", True)


def apply_upgrade_turnkey(conn: sqlite3.Connection, clock: Clock) -> StoreConfigRecord:
    updated = StoreConfigRepository(conn).update_fields({"plan_tier": "paid_turnkey"}, clock)
    EventsOutboxRepository(conn).append_audit_log(
        "action_link",
        "upgrade_turnkey",
        "upgraded",
        clock,
        target_id="store_config",
        metadata={"plan_tier": updated.plan_tier},
    )
    return updated


def configured_connectors(settings: TovaraSettings, store: StoreConfigRecord) -> dict[str, bool]:
    configured = {p for p, conn_id in settings.connector_ids.items() if conn_id.strip()}
    try:
        decoded: Any = json.loads(store.connector_ids_json)
    except json.JSONDecodeError:
        decoded = {}
    if isinstance(decoded, dict):
        for provider, conn_id in cast(dict[Any, Any], decoded).items():
            if isinstance(provider, str) and isinstance(conn_id, str) and conn_id.strip():
                configured.add(provider)
    return {provider: provider in configured for provider in _PROVIDER_ORDER}


def admin_cookie_name(settings: TovaraSettings) -> str:
    return "tovara_admin_dev" if settings.app_env == "local" else "__Host-tovara_admin"


def set_admin_cookie(response: HTMLResponse, settings: TovaraSettings, token: str) -> None:
    response.set_cookie(
        admin_cookie_name(settings),
        token,
        httponly=True,
        samesite="lax",
        secure=settings.app_env != "local",
        path="/",
    )


def is_admin_request(request: Request, settings: TovaraSettings, store: StoreConfigRecord) -> bool:
    cookie = request.cookies.get(admin_cookie_name(settings))
    return verify_admin_session_cookie(cookie, store.admin_session_secret_hash)


def coerce_paused(raw_value: Any) -> bool | None:
    if isinstance(raw_value, bool):
        return raw_value
    if isinstance(raw_value, int) and raw_value in (0, 1):
        return bool(raw_value)
    if isinstance(raw_value, str):
        return _PAUSED_VALUES.get(raw_value.strip().lower())
    return None


def dashboard_html(settings: TovaraSettings, store: StoreConfigRecord) -> str:
    return render_dashboard_page(
        plan_tier=store.plan_tier,
        outbound_paused=bool(store.outbound_paused),
        pause_reason=store.pause_reason,
        replies_used_this_period=store.replies_used_this_period,
        monthly_reply_cap=store.monthly_reply_cap,
        connectors=configured_connectors(settings, store),
    )


def create_admin(conn: sqlite3.Connection, clock: Clock) -> str:
    raw_token = secrets.token_urlsafe(32)
    fields = {"admin_session_secret_hash": hash_capability_token(raw_token)}
    set_store(conn, clock, fields)
    return raw_token


def rotate_mcp_bearer(conn: sqlite3.Connection, clock: Clock) -> str:
    raw_token = f"mcp_{secrets.token_urlsafe(32)}"
    set_store(conn, clock, {"mcp_bearer_token_hash": hash_capability_token(raw_token)})
    return raw_token
