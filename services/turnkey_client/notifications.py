"""Slack Block Kit and Resend HTML founder notification cards for Turnkey."""

from __future__ import annotations

import html
from typing import Any

from tovara_core.gateway import ResendGatewayAdapter, SlackGatewayAdapter
from tovara_core.storage import StoreConfigRecord

_ALERT_SENDER = "alerts@tovara.app"


def _esc(value: str) -> str:
    return html.escape(value, quote=True)


def _one_line(value: str) -> str:
    return " ".join(value.split())


def build_action_url(base_url: str, token: str) -> str:
    """Compose a founder-facing one-click action URL from a raw token."""
    return f"{base_url.rstrip('/')}/actions/{token}"


def _format_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    absolute = abs(cents)
    return f"{sign}${absolute // 100:,}.{absolute % 100:02d}"


def _field(label: str, value: str) -> dict[str, Any]:
    return {"type": "mrkdwn", "text": f"*{label}:*\n{value[:200]}"}


def _header(text: str) -> dict[str, Any]:
    return {"type": "header", "text": {"type": "plain_text", "text": text}}


def _button(label: str, action_id: str, url: str, style: str) -> dict[str, Any]:
    return {
        "type": "button",
        "action_id": action_id,
        "style": style,
        "text": {"type": "plain_text", "text": label},
        "url": url,
    }


def build_drop_approval_blocks(
    product_id: str,
    product_title: str,
    *,
    action_url: str,
    size_table_id: str | None = None,
) -> list[dict[str, Any]]:
    """Build Slack Block Kit blocks for a drop size-table approval card."""
    fields = [_field("Product", product_title), _field("Product ID", product_id)]
    if size_table_id:
        fields.append(_field("Size table", size_table_id))
    return [
        _header("Drop approval needed"),
        {"type": "section", "fields": fields},
        {
            "type": "actions",
            "elements": [
                _button("Approve size table", "approve_size_table", action_url, "primary")
            ],
        },
    ]


def build_approval_email_html(
    product_id: str,
    product_title: str,
    *,
    action_url: str,
    size_table_id: str | None = None,
) -> str:
    """Build an HTML drop-approval email card with every dynamic value escaped."""
    table_row = (
        f"<p><strong>Size table:</strong> {_esc(size_table_id)}</p>" if size_table_id else ""
    )
    return (
        "<html><body><h1>Drop approval needed</h1>"
        f"<p><strong>Product:</strong> {_esc(product_title)}</p>"
        f"<p><strong>Product ID:</strong> {_esc(product_id)}</p>"
        f"{table_row}"
        f'<p><a href="{_esc(action_url)}">Review and approve the size table</a></p>'
        "</body></html>"
    )


def build_xray_alert_blocks(
    check_id: str,
    headline: str,
    estimated_leak_cents: int,
    *,
    action_url: str,
    confidence: str | None = None,
) -> list[dict[str, Any]]:
    """Build Slack Block Kit blocks for a margin X-Ray alert card."""
    fields = [
        _field("Check", check_id),
        _field("Estimated leak", _format_cents(estimated_leak_cents)),
    ]
    if confidence:
        fields.append(_field("Confidence", confidence))
    return [
        _header("Margin X-Ray alert"),
        {"type": "section", "fields": fields},
        {"type": "section", "text": {"type": "mrkdwn", "text": headline[:2900]}},
        {
            "type": "actions",
            "elements": [_button("Pause outbound", "pause_outbound", action_url, "danger")],
        },
    ]


def build_xray_alert_email_html(
    check_id: str,
    headline: str,
    estimated_leak_cents: int,
    *,
    action_url: str,
    confidence: str | None = None,
) -> str:
    """Build an HTML margin X-Ray alert card with every dynamic value escaped."""
    confidence_row = f"<p><strong>Confidence:</strong> {_esc(confidence)}</p>" if confidence else ""
    return (
        "<html><body><h1>Margin X-Ray alert</h1>"
        f"<p><strong>Check:</strong> {_esc(check_id)}</p>"
        f"<p><strong>Headline:</strong> {_esc(headline)}</p>"
        f"<p><strong>Estimated leak:</strong> {_esc(_format_cents(estimated_leak_cents))}</p>"
        f"{confidence_row}"
        f'<p><a href="{_esc(action_url)}">Pause outbound to stop the leak</a></p>'
        "</body></html>"
    )


async def _send_cards(
    *,
    slack_adapter: SlackGatewayAdapter,
    resend_adapter: ResendGatewayAdapter,
    store: StoreConfigRecord,
    slack_text: str,
    blocks: list[dict[str, Any]],
    subject: str,
    html_body: str,
    plain_body: str,
) -> dict[str, Any]:
    slack_sent = False
    email_sent = False
    errors: list[str] = []
    if store.slack_channel_id:
        try:
            await slack_adapter.post_message(
                channel=store.slack_channel_id,
                text=_one_line(slack_text)[:200],
                blocks=blocks,
            )
            slack_sent = True
        except Exception as error:
            errors.append(f"slack:{type(error).__name__}")
    if store.founder_email:
        try:
            await resend_adapter.send_email(
                sender=_ALERT_SENDER,
                recipients=[store.founder_email],
                subject=_one_line(subject)[:200],
                html=html_body,
                text=plain_body,
            )
            email_sent = True
        except Exception as error:
            errors.append(f"email:{type(error).__name__}")
    return {"slack_sent": slack_sent, "email_sent": email_sent, "errors": errors}


async def send_drop_approval_notification(
    *,
    slack_adapter: SlackGatewayAdapter,
    resend_adapter: ResendGatewayAdapter,
    store: StoreConfigRecord,
    product_id: str,
    product_title: str,
    action_url: str,
    size_table_id: str | None = None,
) -> dict[str, Any]:
    """Best-effort Slack and email delivery for a drop approval card."""
    blocks = build_drop_approval_blocks(
        product_id, product_title, action_url=action_url, size_table_id=size_table_id
    )
    html_body = build_approval_email_html(
        product_id, product_title, action_url=action_url, size_table_id=size_table_id
    )
    plain_body = (
        f"Product: {product_title}\nProduct ID: {product_id}\n"
        f"Size table: {size_table_id or 'pending'}\nAction: {action_url}"
    )
    return await _send_cards(
        slack_adapter=slack_adapter,
        resend_adapter=resend_adapter,
        store=store,
        slack_text=f"Drop approval needed: {product_title}",
        blocks=blocks,
        subject=f"Tovara drop approval: {product_title}",
        html_body=html_body,
        plain_body=plain_body,
    )


async def send_xray_alert_notification(
    *,
    slack_adapter: SlackGatewayAdapter,
    resend_adapter: ResendGatewayAdapter,
    store: StoreConfigRecord,
    check_id: str,
    headline: str,
    estimated_leak_cents: int,
    action_url: str,
    confidence: str | None = None,
) -> dict[str, Any]:
    """Best-effort Slack and email delivery for a margin X-Ray alert card."""
    blocks = build_xray_alert_blocks(
        check_id, headline, estimated_leak_cents, action_url=action_url, confidence=confidence
    )
    html_body = build_xray_alert_email_html(
        check_id, headline, estimated_leak_cents, action_url=action_url, confidence=confidence
    )
    plain_body = (
        f"Check: {check_id}\nHeadline: {headline}\n"
        f"Estimated leak: {_format_cents(estimated_leak_cents)}\nAction: {action_url}"
    )
    return await _send_cards(
        slack_adapter=slack_adapter,
        resend_adapter=resend_adapter,
        store=store,
        slack_text=f"Margin X-Ray alert: {headline}",
        blocks=blocks,
        subject=f"Tovara X-Ray alert: {check_id}",
        html_body=html_body,
        plain_body=plain_body,
    )
