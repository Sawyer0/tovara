"""Admin-session cookies and configured store view builders for /connect."""

from __future__ import annotations

import json
from typing import Any, cast

from fastapi import Request
from fastapi.responses import HTMLResponse

from services.mcp_api.auth import verify_admin_session_cookie
from services.mcp_api.connect_pages import PROVIDER_ORDER, render_dashboard_page
from tovara_core.settings import TovaraSettings
from tovara_core.storage import StoreConfigRecord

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


def configured_connectors(settings: TovaraSettings, store: StoreConfigRecord) -> dict[str, bool]:
    configured = {
        provider
        for provider, binding in settings.connector_bindings.items()
        if binding.connection_id.strip()
    }
    configured.update(
        provider for provider, conn_id in settings.connector_ids.items() if conn_id.strip()
    )
    if (
        settings.stripe_provider != "stripe"
        and settings.connector_ids.get(settings.stripe_provider, "").strip()
    ):
        configured.add("stripe")
    try:
        decoded: Any = json.loads(store.connector_ids_json)
    except json.JSONDecodeError:
        decoded = {}
    if isinstance(decoded, dict):
        for provider, conn_id in cast(dict[Any, Any], decoded).items():
            if isinstance(provider, str) and isinstance(conn_id, str) and conn_id.strip():
                configured.add(provider)
            elif isinstance(provider, str) and isinstance(conn_id, dict):
                binding = cast(dict[Any, Any], conn_id)
                if (
                    isinstance(binding.get("connection_id"), str)
                    and binding["connection_id"].strip()
                ):
                    configured.add(provider)
    return {provider: provider in configured for provider in PROVIDER_ORDER}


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


def status_payload(settings: TovaraSettings, store: StoreConfigRecord) -> dict[str, Any]:
    return {
        "ok": True,
        "plan_tier": store.plan_tier,
        "outbound_paused": bool(store.outbound_paused),
        "session_epoch": store.session_epoch,
        "replies_used_this_period": store.replies_used_this_period,
        "monthly_reply_cap": store.monthly_reply_cap,
        "connectors": configured_connectors(settings, store),
    }
