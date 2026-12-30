"""Request parsing, admin context, and constants for /connect routes."""

from __future__ import annotations

import asyncio
import sqlite3
import urllib.parse
from typing import Any, cast

from fastapi import Request

from services.mcp_api import connect_actions as actions
from services.mcp_api import connect_session as session
from tovara_core.clock import Clock
from tovara_core.settings import TovaraSettings
from tovara_core.storage import StoreConfigRecord

ALLOWED_UPGRADE_PLANS: tuple[str, ...] = ("paid_high_volume", "paid_turnkey")
CLAIMED_TITLE = "Bootstrap token already claimed"
CLAIMED_MSG = "This Sprite is already connected."
MOCK_META_UNAVAILABLE = "Mock Meta sandbox unavailable on the meta connector."


def state(request: Request, name: str) -> Any:
    value: Any = getattr(request.app.state, name, None)
    if value is None:
        raise RuntimeError(f"app.state.{name} is not initialized")
    return value


async def admin_context(
    request: Request,
) -> tuple[sqlite3.Connection, TovaraSettings, Clock, StoreConfigRecord] | None:
    conn = cast(sqlite3.Connection, state(request, "conn"))
    settings = cast(TovaraSettings, state(request, "settings"))
    store = await asyncio.to_thread(actions.load_store, conn)
    if not session.is_admin_request(request, settings, store):
        return None
    return conn, settings, cast(Clock, state(request, "clock")), store


async def read_payload(request: Request) -> dict[str, Any]:
    try:
        if "application/json" in request.headers.get("content-type", "").lower():
            decoded: Any = await request.json()
            return cast(dict[str, Any], decoded) if isinstance(decoded, dict) else {}
        body = await request.body()
        parsed = urllib.parse.parse_qs(body.decode("utf-8"), keep_blank_values=True)
    except (ValueError, UnicodeDecodeError):
        return {}
    return {key: pairs[-1] for key, pairs in parsed.items() if pairs}
