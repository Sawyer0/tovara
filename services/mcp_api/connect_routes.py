"""Server-rendered /connect onboarding/control routes and /actions link routes."""

from __future__ import annotations

import asyncio
import hmac
import sqlite3
import uuid
from collections.abc import Sequence
from typing import Any, cast

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from services.mcp_api import connect_actions as actions
from services.mcp_api import connect_pages as pages
from services.mcp_api import connect_session as session
from services.mcp_api.auth import hash_capability_token
from services.mcp_api.connect_request import (
    ALLOWED_UPGRADE_PLANS,
    CLAIMED_MSG,
    CLAIMED_TITLE,
    MOCK_META_UNAVAILABLE,
    admin_context,
    read_payload,
    state,
)
from tovara_core import actions as core_actions
from tovara_core.gateway import GatewayTransportError
from tovara_core.settings import validate_public_https_url

_SECURITY_HEADERS: dict[str, str] = {
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'self'; style-src 'self'; frame-ancestors 'none'",
}


def _html_response(content: str, status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(content=content, status_code=status_code, headers=dict(_SECURITY_HEADERS))


def _message_page(
    title: str, message: str, status_code: int = 200, details: Sequence[tuple[str, str]] = ()
) -> HTMLResponse:
    return _html_response(pages.render_message_page(title, message, details), status_code)


async def connect_page(request: Request) -> HTMLResponse:
    conn = cast(sqlite3.Connection, state(request, "conn"))
    settings = state(request, "settings")
    store = await asyncio.to_thread(actions.load_store, conn)
    if session.is_admin_request(request, settings, store):
        return _html_response(session.dashboard_html(settings, store))
    return _html_response(pages.render_login_page(), 401)


async def claim_connect(request: Request) -> HTMLResponse:
    settings = state(request, "settings")
    payload = await read_payload(request)
    raw_token = payload.get("bootstrap_token")
    provided = raw_token.strip() if isinstance(raw_token, str) else ""
    expected = (settings.bootstrap_token or "").strip()
    provided_digest = hash_capability_token(provided)
    expected_digest = hash_capability_token(expected)
    matches = hmac.compare_digest(provided_digest, expected_digest)
    if not expected or not provided or not matches:
        return _html_response(pages.render_login_page(), 401)
    conn = cast(sqlite3.Connection, state(request, "conn"))
    store = await asyncio.to_thread(actions.load_store, conn)
    if store.bootstrap_claimed == 1:
        return _message_page(CLAIMED_TITLE, CLAIMED_MSG, 409)
    claimed = await asyncio.to_thread(actions.claim_bootstrap_admin, conn, state(request, "clock"))
    if claimed is None:
        return _message_page(CLAIMED_TITLE, CLAIMED_MSG, 409)
    raw_admin, claimed_store = claimed
    response = _html_response(session.dashboard_html(settings, claimed_store))
    session.set_admin_cookie(response, settings, raw_admin)
    return response


async def rotate_mcp_token(request: Request) -> HTMLResponse:
    context = await admin_context(request)
    if context is None:
        return _html_response(pages.render_login_page(), 401)
    conn, _, clock, _ = context
    raw_token = await asyncio.to_thread(actions.rotate_mcp_bearer, conn, clock)
    return _message_page(
        "MCP token rotated",
        "Copy this bearer token now. It is shown once.",
        200,
        [("MCP bearer token", raw_token)],
    )


async def toggle_pause(request: Request) -> HTMLResponse:
    if await admin_context(request) is None:
        return _html_response(pages.render_login_page(), 401)
    payload = await read_payload(request)
    paused = session.coerce_paused(payload.get("paused"))
    if paused is None:
        return _message_page("Invalid pause request", "Provide paused=true or paused=false.", 400)
    raw_reason = payload.get("reason")
    fallback = "paused via connect" if paused else "resumed via connect"
    reason = raw_reason.strip() if isinstance(raw_reason, str) and raw_reason.strip() else fallback
    updated = await state(request, "facade").set_outbound_pause(paused, reason)
    return _message_page(
        "Kill switch updated", "Outbound pause state updated.", 200, pages.pause_details(updated)
    )


async def upgrade_plan(request: Request) -> HTMLResponse:
    if await admin_context(request) is None:
        return _html_response(pages.render_login_page(), 401)
    settings = state(request, "settings")
    payload = await read_payload(request)
    raw_plan = payload.get("plan")
    plan = raw_plan.strip() if isinstance(raw_plan, str) else ""
    override_price = (settings.stripe_price_id or "").strip() if plan == "paid_turnkey" else ""
    price_id = override_price or settings.stripe_price_ids.get(plan, "").strip()
    if plan not in ALLOWED_UPGRADE_PLANS or not price_id:
        return _message_page("Invalid upgrade plan", "Choose a supported plan tier.", 400)
    try:
        checkout_payload = actions.build_checkout_payload(settings, plan, price_id)
    except ValueError:
        return _message_page("Upgrade unavailable", "Configured base URL is invalid.", 502)
    try:
        facade = state(request, "facade")
        checkout_session = await facade.stripe_adapter.create_checkout_session(checkout_payload)
    except (GatewayTransportError, ValueError):
        return _message_page("Upgrade unavailable", "Stripe Checkout failed.", 502)
    raw_url = checkout_session.get("url")
    if not isinstance(raw_url, str) or not raw_url.strip():
        return _message_page("Upgrade unavailable", "Stripe returned no Checkout URL.", 502)
    try:
        validated_url = validate_public_https_url(raw_url.strip(), app_env=settings.app_env)
        checkout_page = pages.render_checkout_page(validated_url, app_env=settings.app_env)
    except ValueError:
        return _message_page("Upgrade unavailable", "Stripe returned an invalid URL.", 502)
    return _html_response(checkout_page)


async def trigger_drop(request: Request) -> HTMLResponse:
    if await admin_context(request) is None:
        return _html_response(pages.render_login_page(), 401)
    comment_id = f"cmt_drop_{uuid.uuid4().hex[:12]}"
    try:
        await state(request, "facade").meta_adapter.seed_sandbox_comment(
            comment_id=comment_id, text=actions.SANDBOX_COMMENT_TEXT
        )
    except (GatewayTransportError, ValueError):
        return _message_page("Mock Meta sandbox unavailable", MOCK_META_UNAVAILABLE, 502)
    conn = cast(sqlite3.Connection, state(request, "conn"))
    clock = state(request, "clock")
    await asyncio.to_thread(actions.enqueue_meta_fetch_verify, conn, clock, comment_id)
    state(request, "runner").notify()
    details = [("Comment ID", comment_id), ("Outbox job", "meta_fetch_verify")]
    return _message_page(
        "Simulated IG drop rush", "Seeded comment; fetch-back queued.", 200, details
    )


async def preview_action(token: str, request: Request) -> HTMLResponse:
    conn = cast(sqlite3.Connection, state(request, "conn"))
    clock = state(request, "clock")
    try:
        record = await asyncio.to_thread(actions.preview_action_token, conn, clock, token)
    except core_actions.UnsupportedActionTypeError:
        return _message_page("Unsupported action type", "This action type cannot be applied.", 400)
    if record is None:
        return _message_page("Action link unavailable", "Unknown, expired, or used link.", 404)
    body = pages.render_action_preview_page(record.action_type, record.target_id, token)
    return _html_response(body)


async def redeem_action(token: str, request: Request) -> HTMLResponse:
    conn = cast(sqlite3.Connection, state(request, "conn"))
    clock = state(request, "clock")
    try:
        result = await asyncio.to_thread(actions.redeem_and_apply_action, conn, clock, token)
    except core_actions.UnsupportedActionTypeError:
        return _message_page("Unsupported action type", "This action type cannot be applied.", 400)
    except core_actions.ActionTokenNotFoundError:
        return _message_page("Action link not found", "This action link is unknown.", 404)
    except (
        core_actions.ActionTokenExpiredError,
        core_actions.ActionTokenAlreadyConsumedError,
        core_actions.ActionTokenError,
    ):
        return _message_page("Action link unavailable", "Expired or already used.", 410)
    except Exception:
        return _message_page("Action failed", "Check the dashboard.", 500)
    status_code, title, message, details = pages.action_result_view(
        result.action_type, result.approved_table, result.store
    )
    return _message_page(title, message, status_code, details)


async def public_status(request: Request) -> JSONResponse:
    settings = state(request, "settings")
    store = await asyncio.to_thread(actions.load_store, state(request, "conn"))
    return JSONResponse(content=session.status_payload(settings, store))


def create_connect_router() -> APIRouter:
    connect_router = APIRouter()
    specs: list[tuple[str, Any, str]] = [
        ("/connect", connect_page, "GET"),
        ("/connect/claim", claim_connect, "POST"),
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
