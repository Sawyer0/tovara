"""Server-rendered HTML pages and view formatters for the /connect surface."""

from __future__ import annotations

import html
from collections.abc import Mapping, Sequence
from typing import Any, Literal, cast

from tovara_core.settings import validate_public_https_url
from tovara_core.storage import SkuSizeTableRecord, StoreConfigRecord

PROVIDER_ORDER: tuple[str, ...] = (
    "shopify",
    "meta",
    "slack",
    "stripe",
    "resend",
    "llm",
    "gorgias",
    "klaviyo",
    "loop_returns",
    "redo",
)
OPTIONAL_CONNECTOR_PROVIDERS: frozenset[str] = frozenset(
    {"gorgias", "klaviyo", "loop_returns", "redo"}
)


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
        '<form method="post" action="/connect/claim">'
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
    providers = [p for p in PROVIDER_ORDER if p in connectors]
    providers.extend(p for p in connectors if p not in PROVIDER_ORDER)

    def _label(provider: str) -> str:
        if connectors[provider]:
            return "configured"
        return (
            "optional (not configured)" if provider in OPTIONAL_CONNECTOR_PROVIDERS else "missing"
        )

    rows = "".join(f"<li>{_escape(p)}: {_escape(_label(p))}</li>" for p in providers)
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


def render_checkout_page(
    checkout_url: str,
    *,
    app_env: Literal["local", "staging", "production"] = "production",
) -> str:
    validated_url = validate_public_https_url(checkout_url, app_env=app_env)
    url = _escape(validated_url)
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


def pause_details(store: Any) -> list[tuple[str, str]]:
    data: dict[str, Any]
    if isinstance(store, dict):
        data = cast(dict[str, Any], store)
    else:
        data = {"outbound_paused": store.outbound_paused, "session_epoch": store.session_epoch}
    return [
        ("Outbound paused", "yes" if bool(data.get("outbound_paused")) else "no"),
        ("Session epoch", str(data.get("session_epoch", ""))),
    ]


def action_result_view(
    action_type: str,
    approved_table: SkuSizeTableRecord | None,
    store: StoreConfigRecord | None,
) -> tuple[int, str, str, list[tuple[str, str]]]:
    if action_type == "approve_size_table":
        if approved_table is None:
            return (500, "Action failed", "Check the dashboard.", [])
        details = [
            ("Size table", approved_table.size_table_id),
            ("Product", approved_table.product_id),
            ("Status", f"{approved_table.status} v{approved_table.version}"),
        ]
        return (200, "Size table approved", "Live IG replies armed.", details)
    if action_type == "pause_outbound":
        if store is None:
            return (500, "Action failed", "Check the dashboard.", [])
        return (200, "Kill switch updated", "Outbound state updated.", pause_details(store))
    if action_type == "upgrade_turnkey":
        if store is None:
            return (500, "Action failed", "Check the dashboard.", [])
        details = [("Plan tier", store.plan_tier)]
        return (200, "Turnkey upgraded", "Plan tier is now paid_turnkey.", details)
    return (400, "Unsupported action type", "This action type cannot be applied.", [])
