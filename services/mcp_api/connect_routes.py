"""Server-rendered /connect onboarding/control routes and /actions link routes."""

from __future__ import annotations

import asyncio
import hmac
import sqlite3
import urllib.parse
from collections.abc import Sequence
from typing import Any, cast

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from services.mcp_api import connect_pages as pages
from tovara_core import actions as core_actions
from tovara_core.gateway import GatewayTransportError

_RESUME_TARGETS: frozenset[str] = frozenset({"resume", "false", "0"})
_SECURITY_HEADERS: dict[str, str] = {
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'"
    ),
}


def _html_response(content: str, status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(content=content, status_code=status_code, headers=dict(_SECURITY_HEADERS))


def _message_page(
    title: str,
    message: str,
    status_code: int = 200,
    details: Sequence[tuple[str, str]] = (),
) -> HTMLResponse:
    return _html_response(pages.render_message_page(title, message, details), status_code)


def _state(request: Request, name: str) -> Any:
    value: Any = getattr(request.app.state, name, None)
    if value is None:
        raise RuntimeError(f"app.state.{name} is not initialized")
    return value


async def _admin_context(request: Request) -> tuple[sqlite3.Connection, Any, Any, Any] | None:
    conn = cast(sqlite3.Connection, _state(request, "conn"))
    settings = _state(request, "settings")
    store = await asyncio.to_thread(pages.load_store, conn)
    if not pages.is_admin_request(request, settings, store):
        return None
    return conn, settings, _state(request, "clock"), store


async def _read_payload(request: Request) -> dict[str, Any]:
    try:
        if "application/json" in request.headers.get("content-type", "").lower():
            decoded: Any = await request.json()
            return cast(dict[str, Any], decoded) if isinstance(decoded, dict) else {}
        body = await request.body()
        parsed = urllib.parse.parse_qs(body.decode("utf-8"), keep_blank_values=True)
    except (ValueError, UnicodeDecodeError):
        return {}
    return {key: pairs[-1] for key, pairs in parsed.items() if pairs}


def _pause_details(updated: dict[str, Any]) -> list[tuple[str, str]]:
    return [
        ("Outbound paused", "yes" if bool(updated.get("outbound_paused")) else "no"),
        ("Session epoch", str(updated.get("session_epoch", ""))),
    ]


async def connect_page(request: Request) -> HTMLResponse:
    conn = cast(sqlite3.Connection, _state(request, "conn"))
    settings = _state(request, "settings")
    store = await asyncio.to_thread(pages.load_store, conn)
    provided = request.query_params.get("bootstrap_token")
    expected = settings.bootstrap_token or ""
    if provided and expected and hmac.compare_digest(provided.encode(), expected.encode()):
        raw_admin = await asyncio.to_thread(pages.create_admin, conn, _state(request, "clock"))
        response = _html_response(pages.dashboard_html(settings, store))
        pages.set_admin_cookie(response, settings, raw_admin)
        return response
    if pages.is_admin_request(request, settings, store):
        return _html_response(pages.dashboard_html(settings, store))
    return _html_response(pages.render_login_page(), 401)


async def rotate_mcp_token(request: Request) -> HTMLResponse:
    context = await _admin_context(request)
    if context is None:
        return _html_response(pages.render_login_page(), 401)
    conn, _, clock, _ = context
    raw_token = await asyncio.to_thread(pages.rotate_mcp_bearer, conn, clock)
    return _message_page(
        "MCP token rotated",
        "Copy this bearer token now. It is shown once.",
        200,
        [("MCP bearer token", raw_token)],
    )


async def toggle_pause(request: Request) -> HTMLResponse:
    if await _admin_context(request) is None:
        return _html_response(pages.render_login_page(), 401)
    payload = await _read_payload(request)
    paused = pages.coerce_paused(payload.get("paused"))
    if paused is None:
        return _message_page("Invalid pause request", "Provide paused=true or paused=false.", 400)
    raw_reason = payload.get("reason")
    fallback = "paused via connect" if paused else "resumed via connect"
    reason = raw_reason.strip() if isinstance(raw_reason, str) and raw_reason.strip() else fallback
    updated = await _state(request, "facade").set_outbound_pause(paused, reason)
    return _message_page(
        "Kill switch updated", "Outbound pause state updated.", 200, _pause_details(updated)
    )


async def upgrade_plan(request: Request) -> HTMLResponse:
    if await _admin_context(request) is None:
        return _html_response(pages.render_login_page(), 401)
    payload = await _read_payload(request)
    raw_plan = payload.get("plan")
    plan = raw_plan.strip() if isinstance(raw_plan, str) and raw_plan.strip() else "paid_turnkey"
    base_url = str(request.base_url).rstrip("/")
    price_id = getattr(_state(request, "facade").settings, "stripe_price_id", None) or plan
    checkout_payload = {
        "mode": "subscription",
        "line_items": [{"price": price_id, "quantity": 1}],
        "client_reference_id": plan,
        "metadata": {"store_id": "1", "plan_tier": plan},
        "success_url": f"{base_url}/connect?upgrade=success",
        "cancel_url": f"{base_url}/connect?upgrade=cancel",
    }
    try:
        session = await _state(request, "facade").stripe_adapter.create_checkout_session(
            checkout_payload
        )
    except (GatewayTransportError, ValueError):
        return _message_page("Upgrade unavailable", "Stripe Checkout failed.", 502)
    raw_url = session.get("url")
    if not isinstance(raw_url, str) or not raw_url.strip():
        return _message_page("Upgrade unavailable", "Stripe returned no Checkout URL.", 502)
    return _html_response(pages.render_checkout_page(raw_url.strip()))


async def trigger_drop(request: Request) -> HTMLResponse:
    if await _admin_context(request) is None:
        return _html_response(pages.render_login_page(), 401)
    return _message_page("Simulated IG drop rush", "Demo trigger acknowledged.", 200)


async def preview_action(token: str, request: Request) -> HTMLResponse:
    record = await asyncio.to_thread(
        pages.preview_action_token,
        _state(request, "conn"),
        _state(request, "clock"),
        token,
    )
    if record is None:
        return _message_page("Action link unavailable", "Unknown, expired, or used link.", 404)
    return _html_response(
        pages.render_action_preview_page(record.action_type, record.target_id, token)
    )


async def redeem_action(token: str, request: Request) -> HTMLResponse:
    conn = cast(sqlite3.Connection, _state(request, "conn"))
    clock = _state(request, "clock")
    try:
        record = await asyncio.to_thread(pages.redeem_action_token, conn, clock, token)
    except core_actions.ActionTokenNotFoundError:
        return _message_page("Action link not found", "This action link is unknown.", 404)
    except (
        core_actions.ActionTokenExpiredError,
        core_actions.ActionTokenAlreadyConsumedError,
        core_actions.ActionTokenError,
    ):
        return _message_page("Action link unavailable", "Expired or already used.", 410)
    try:
        if record.action_type == "approve_size_table":
            approved = await asyncio.to_thread(
                pages.approve_table_action, conn, clock, record.target_id
            )
            return _message_page(
                "Size table approved",
                "Live IG replies armed.",
                200,
                [
                    ("Size table", approved.size_table_id),
                    ("Product", approved.product_id),
                    ("Status", f"{approved.status} v{approved.version}"),
                ],
            )
        if record.action_type == "pause_outbound":
            paused = record.target_id.strip().lower() not in _RESUME_TARGETS
            updated = await _state(request, "facade").set_outbound_pause(
                paused, f"action_token:{record.target_id}"
            )
            return _message_page(
                "Kill switch updated", "Outbound state updated.", 200, _pause_details(updated)
            )
        updated_store = await asyncio.to_thread(pages.apply_upgrade_turnkey, conn, clock)
        return _message_page(
            "Turnkey upgraded",
            "Plan tier is now paid_turnkey.",
            200,
            [("Plan tier", updated_store.plan_tier)],
        )
    except Exception:
        return _message_page("Action failed", "Check the dashboard.", 500)


async def public_status(request: Request) -> JSONResponse:
    settings = _state(request, "settings")
    store = await asyncio.to_thread(pages.load_store, _state(request, "conn"))
    return JSONResponse(
        content={
            "ok": True,
            "plan_tier": store.plan_tier,
            "outbound_paused": bool(store.outbound_paused),
            "session_epoch": store.session_epoch,
            "replies_used_this_period": store.replies_used_this_period,
            "monthly_reply_cap": store.monthly_reply_cap,
            "connectors": pages.configured_connectors(settings, store),
        }
    )


def create_connect_router() -> APIRouter:
    connect_router = APIRouter()
    specs: list[tuple[str, Any, str]] = [
        ("/connect", connect_page, "GET"),
        ("/connect/rotate-mcp-token", rotate_mcp_token, "POST"),
        ("/connect/pause", toggle_pause, "POST"),
        ("/connect/upgrade", upgrade_plan, "POST"),
        ("/connect/trigger-drop", trigger_drop, "POST"),
        ("/actions/{token}", preview_action, "GET"),
        ("/actions/{token}", redeem_action, "POST"),
        ("/status", public_status, "GET"),
    ]
    for path, endpoint, method in specs:
        connect_router.add_api_route(path, endpoint, methods=[method], response_model=None)
    return connect_router


router = create_connect_router()
