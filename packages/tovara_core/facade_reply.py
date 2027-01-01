"""Async reply-dispatch and escalation flows used by the MCP core facade."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Mapping
from typing import Any

from tovara_core.clock import Clock
from tovara_core.facade_dispatch import (
    ReplyOutcome,
    claim_reply,
    escalate_inquiry,
    finalize_reply,
    load_inquiry,
    load_inquiry_and_store,
    reply_payload,
)
from tovara_core.facade_gorgias import guard_gorgias_takeover
from tovara_core.facade_notify import notify_escalation
from tovara_core.gateway import (
    GatewayTransportError,
    GorgiasGatewayAdapter,
    MetaGatewayAdapter,
    ResendGatewayAdapter,
    SlackGatewayAdapter,
)
from tovara_core.settings import TovaraSettings


async def send_sizing_reply(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    meta_adapter: MetaGatewayAdapter,
    *,
    inquiry_id: str,
    idempotency_key: str,
    recommended_size: str,
    variant_id: str,
    cited_measurements_cm: Mapping[str, float],
    reply_text: str,
    gorgias_adapter: GorgiasGatewayAdapter | None = None,
) -> dict[str, Any]:
    """Claim a policy-gated reply, send once via Meta, and finalize its state."""
    if gorgias_adapter is not None:
        await guard_gorgias_takeover(
            conn,
            settings,
            clock,
            gorgias_adapter,
            inquiry_id=inquiry_id,
            idempotency_key=idempotency_key,
        )
    plan = await asyncio.to_thread(
        claim_reply,
        conn,
        settings,
        clock,
        inquiry_id=inquiry_id,
        idempotency_key=idempotency_key,
        recommended_size=recommended_size,
        variant_id=variant_id,
        cited_measurements_cm=cited_measurements_cm,
        reply_text=reply_text,
    )
    if plan.idempotent_replay:
        inquiry = await asyncio.to_thread(load_inquiry, conn, inquiry_id)
        return reply_payload(plan, inquiry, outcome="idempotent_replay", idempotent_replay=True)
    inquiry, store = await asyncio.to_thread(load_inquiry_and_store, conn, inquiry_id)
    full_text = (
        plan.reply_text
        if plan.cart_permalink in plan.reply_text
        else f"{plan.reply_text} {plan.cart_permalink}"
    )
    outcome: ReplyOutcome = "success"
    status_code: int | None = None
    error_message: str | None = None
    try:
        if plan.source_kind == "comment":
            comment_id = inquiry.sender_reply_target_id or inquiry.external_event_id
            await meta_adapter.send_private_reply(
                comment_id, full_text, ig_user_id=store.ig_user_id
            )
        else:
            recipient_id = inquiry.sender_reply_target_id or inquiry.external_event_id
            await meta_adapter.send_dm_reply(recipient_id, full_text, ig_user_id=store.ig_user_id)
    except GatewayTransportError as error:
        outcome = error.kind
        status_code = error.status_code
        error_message = error.message
    except Exception as error:
        outcome = "post_connect_5xx"
        error_message = str(error)
    final = await asyncio.to_thread(
        finalize_reply,
        conn,
        settings,
        clock,
        inquiry_id=inquiry_id,
        idempotency_key=plan.idempotency_key,
        outcome=outcome,
        status_code=status_code,
        error_message=error_message,
    )
    return reply_payload(plan, final, outcome=outcome, idempotent_replay=False)


async def escalate_inquiry_with_alerts(
    conn: sqlite3.Connection,
    clock: Clock,
    slack_adapter: SlackGatewayAdapter,
    resend_adapter: ResendGatewayAdapter,
    *,
    inquiry_id: str,
    reason: str,
    summary: str,
    gorgias_adapter: GorgiasGatewayAdapter | None = None,
) -> dict[str, Any]:
    """Persist escalation and attempt founder Slack/email notifications."""
    updated, store = await asyncio.to_thread(
        escalate_inquiry, conn, clock, inquiry_id, reason, summary
    )
    slack_sent, email_sent, errors = await notify_escalation(
        slack_adapter=slack_adapter,
        resend_adapter=resend_adapter,
        store=store,
        inquiry_id=inquiry_id,
        reason=reason,
        summary=summary,
    )
    gorgias_sent = False
    gorgias_ticket_id: str | None = None
    if gorgias_adapter is not None and gorgias_adapter.is_configured():
        try:
            ticket = await gorgias_adapter.create_escalation_ticket(
                inquiry=updated,
                reason=reason,
                summary=summary,
                shop_domain=store.shop_domain,
            )
            gorgias_ticket_id = ticket["ticket_id"]
            gorgias_sent = True
        except Exception as error:
            errors.append(f"gorgias:{type(error).__name__}")
    result: dict[str, Any] = {
        "inquiry": updated.model_dump(),
        "reason": reason,
        "summary": summary,
        "slack_sent": slack_sent,
        "email_sent": email_sent,
        "gorgias_sent": gorgias_sent,
        "gorgias_ticket_id": gorgias_ticket_id,
    }
    if errors:
        result["notification_errors"] = errors
    return result
