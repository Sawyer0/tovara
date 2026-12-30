"""Founder escalation notifications through Slack and Resend gateway adapters."""

from __future__ import annotations

import html

from tovara_core.gateway import ResendGatewayAdapter, SlackGatewayAdapter
from tovara_core.storage import StoreConfigRecord


def _slack_blocks(inquiry_id: str, reason: str, summary: str) -> list[dict[str, object]]:
    return [
        {"type": "header", "text": {"type": "plain_text", "text": "IG inquiry escalated"}},
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Inquiry:*\n{inquiry_id}"},
                {"type": "mrkdwn", "text": f"*Reason:*\n{reason}"},
            ],
        },
        {"type": "section", "text": {"type": "mrkdwn", "text": summary[:2900]}},
    ]


async def notify_escalation(
    *,
    slack_adapter: SlackGatewayAdapter,
    resend_adapter: ResendGatewayAdapter,
    store: StoreConfigRecord,
    inquiry_id: str,
    reason: str,
    summary: str,
) -> tuple[bool, bool, list[str]]:
    """Attempt Slack and email notifications; never fail the persisted escalation."""
    slack_sent = False
    email_sent = False
    errors: list[str] = []
    if store.slack_channel_id:
        try:
            await slack_adapter.post_message(
                channel=store.slack_channel_id,
                text=f"IG inquiry escalation: {reason}",
                blocks=_slack_blocks(inquiry_id, reason, summary),
            )
            slack_sent = True
        except Exception as error:
            errors.append(f"slack:{type(error).__name__}")
    if store.founder_email:
        escaped_id = html.escape(inquiry_id, quote=True)
        escaped_reason = html.escape(reason, quote=True)
        escaped_summary = html.escape(summary, quote=True)
        html_body = (
            "<h1>IG inquiry escalated</h1>"
            f"<p><strong>Inquiry:</strong> {escaped_id}</p>"
            f"<p><strong>Reason:</strong> {escaped_reason}</p>"
            f"<p>{escaped_summary}</p>"
        )
        plain_body = f"Inquiry: {inquiry_id}\nReason: {reason}\nSummary: {summary}"
        try:
            await resend_adapter.send_email(
                sender="alerts@tovara.app",
                recipients=[store.founder_email],
                subject=f"Tovara escalation: {reason}"[:200],
                html=html_body,
                text=plain_body,
            )
            email_sent = True
        except Exception as error:
            errors.append(f"email:{type(error).__name__}")
    return slack_sent, email_sent, errors
