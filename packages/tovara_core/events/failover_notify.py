"""Founder-facing dead-man failover alerts with single-use upgrade actions."""

from __future__ import annotations

import asyncio
import html
import sqlite3
from collections.abc import Mapping
from typing import Any

from tovara_core.actions import ActionTokenService
from tovara_core.clock import Clock
from tovara_core.gateway import ResendGatewayAdapter, SlackGatewayAdapter
from tovara_core.settings import TovaraSettings, validate_public_https_url
from tovara_core.storage import EventsOutboxRepository, StoreConfigRepository

_ACTION_TOKEN_TTL_SECONDS = 7 * 24 * 60 * 60
_ALERT_SENDER = "alerts@tovara.app"


async def deliver_founder_upgrade_alert(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    payload: Mapping[str, Any],
    *,
    slack_adapter: SlackGatewayAdapter | None,
    resend_adapter: ResendGatewayAdapter | None,
) -> dict[str, Any]:
    """Mint an upgrade action and attempt configured Slack and email delivery."""
    store = await asyncio.to_thread(StoreConfigRepository(conn).get)
    base_url = validate_public_https_url(
        settings.public_base_url,
        app_env=settings.app_env,
        allow_query_fragment=False,
    )
    inquiry_value = payload.get("inquiry_id")
    inquiry_id = inquiry_value if isinstance(inquiry_value, str) else "unknown"
    can_deliver = (slack_adapter is not None and bool(store.slack_channel_id)) or (
        resend_adapter is not None and bool(store.founder_email)
    )
    if not can_deliver:
        await asyncio.to_thread(
            EventsOutboxRepository(conn).append_audit_log,
            "system",
            "founder_upgrade_alert_delivery",
            "delivery_unavailable",
            clock,
            target_id=inquiry_id,
            metadata={
                "alert_kind": "founder_upgrade",
                "slack_sent": False,
                "email_sent": False,
                "errors": {},
            },
        )
        return {"slack_sent": False, "email_sent": False, "outcome": "delivery_unavailable"}
    token = await asyncio.to_thread(
        ActionTokenService(conn, clock).mint_token,
        "upgrade_turnkey",
        "store_config",
        _ACTION_TOKEN_TTL_SECONDS,
    )
    action_url = f"{base_url.rstrip('/')}/actions/{token}"
    message = "Tovara needs attention: an inquiry exceeded the agent reply SLA. "
    message += f"Enable Turnkey autopilot: {action_url}"
    slack_sent = False
    email_sent = False
    errors: dict[str, str] = {}
    if slack_adapter is not None and store.slack_channel_id:
        try:
            await slack_adapter.post_message(channel=store.slack_channel_id, text=message)
            slack_sent = True
        except Exception as error:
            errors["slack"] = type(error).__name__
    if resend_adapter is not None and store.founder_email:
        try:
            escaped_url = html.escape(action_url, quote=True)
            await resend_adapter.send_email(
                sender=_ALERT_SENDER,
                recipients=[store.founder_email],
                subject="Tovara agent reply timeout",
                html=(
                    "<html><body><p>An inquiry exceeded the agent reply SLA.</p>"
                    f'<p><a href="{escaped_url}">Enable Turnkey autopilot</a></p>'
                    "</body></html>"
                ),
                text=message,
            )
            email_sent = True
        except Exception as error:
            errors["resend"] = type(error).__name__
    outcome = "delivered" if slack_sent or email_sent else "delivery_unavailable"
    metadata = {
        "alert_kind": "founder_upgrade",
        "slack_sent": slack_sent,
        "email_sent": email_sent,
        "errors": errors,
    }
    await asyncio.to_thread(
        EventsOutboxRepository(conn).append_audit_log,
        "system",
        "founder_upgrade_alert_delivery",
        outcome,
        clock,
        target_id=inquiry_id,
        metadata=metadata,
    )
    return {"slack_sent": slack_sent, "email_sent": email_sent, "outcome": outcome}
