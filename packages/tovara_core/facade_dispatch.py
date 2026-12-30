"""Synchronous dispatch, escalation, approval, and pause operations for the facade."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from typing import Any, Literal

from tovara_core.clock import Clock
from tovara_core.dispatch import (
    ClaimedReplyPlan,
    finalize_reply_dispatch,
    validate_and_claim_sizing_reply,
)
from tovara_core.settings import TovaraSettings
from tovara_core.sizing import SizingTableService
from tovara_core.storage import (
    EventsOutboxRepository,
    IgInquiryRecord,
    InquiryNotFoundError,
    SizingInquiryRepository,
    SkuSizeTableRecord,
    StoreConfigRecord,
    StoreConfigRepository,
)

ReplyOutcome = Literal[
    "success", "pre_connect", "rate_limited", "post_connect_5xx", "timeout", "client_4xx"
]


def load_store(conn: sqlite3.Connection) -> StoreConfigRecord:
    """Load the single-tenant store_config row."""
    return StoreConfigRepository(conn).get()


def load_inquiry(conn: sqlite3.Connection, inquiry_id: str) -> IgInquiryRecord | None:
    """Load one inquiry record if present."""
    return SizingInquiryRepository(conn).get_inquiry(inquiry_id)


def load_inquiry_and_store(
    conn: sqlite3.Connection, inquiry_id: str
) -> tuple[IgInquiryRecord, StoreConfigRecord]:
    """Load an inquiry and store config, failing closed when the inquiry is absent."""
    inquiry = load_inquiry(conn, inquiry_id)
    if inquiry is None:
        raise InquiryNotFoundError(inquiry_id)
    return inquiry, load_store(conn)


def claim_reply(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    *,
    inquiry_id: str,
    idempotency_key: str,
    recommended_size: str,
    variant_id: str,
    cited_measurements_cm: Mapping[str, float],
    reply_text: str,
) -> ClaimedReplyPlan:
    """Run the deterministic policy gate and atomically claim dispatching."""
    return validate_and_claim_sizing_reply(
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


def finalize_reply(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    *,
    inquiry_id: str,
    idempotency_key: str,
    outcome: ReplyOutcome,
    status_code: int | None,
    error_message: str | None,
) -> IgInquiryRecord:
    """Apply the terminal or rollback state transition after one Meta attempt."""
    return finalize_reply_dispatch(
        conn,
        settings,
        clock,
        inquiry_id=inquiry_id,
        idempotency_key=idempotency_key,
        outcome=outcome,
        status_code=status_code,
        error_message=error_message,
    )


def extract_draft_table(
    conn: sqlite3.Connection,
    clock: Clock,
    product_id: str,
    raw_techpack_text: str | None,
    ig_media_ids: list[str] | None,
) -> SkuSizeTableRecord:
    """Parse product HTML/metafields/techpack into a draft size table."""
    return SizingTableService(conn, clock).extract_draft(
        product_id, raw_techpack_text, ig_media_ids
    )


def approve_size_table(
    conn: sqlite3.Connection,
    clock: Clock,
    size_table_id: str,
    confirm_arm_live_ig: bool,
    fit_notes_override: str | None,
    ig_media_ids: list[str] | None,
) -> SkuSizeTableRecord:
    """Promote a size table to approved with explicit live-IG confirmation."""
    return SizingTableService(conn, clock).approve_table(
        size_table_id,
        "founder",
        confirm_arm_live_ig,
        fit_notes_override,
        ig_media_ids,
    )


def escalate_inquiry(
    conn: sqlite3.Connection,
    clock: Clock,
    inquiry_id: str,
    reason: str,
    summary: str,
) -> tuple[IgInquiryRecord, StoreConfigRecord]:
    """Mark an inquiry escalated and append an audit log entry."""
    inquiries = SizingInquiryRepository(conn)
    if inquiries.get_inquiry(inquiry_id) is None:
        raise InquiryNotFoundError(inquiry_id)
    updated = inquiries.update_inquiry_status(inquiry_id, "escalated", reason, clock)
    EventsOutboxRepository(conn).append_audit_log(
        actor="system",
        action="escalate_ig_inquiry",
        outcome="escalated",
        clock=clock,
        target_id=inquiry_id,
        metadata={"reason": reason, "summary": summary},
    )
    return updated, load_store(conn)


def pause_outbound(
    conn: sqlite3.Connection, clock: Clock, paused: bool, reason: str
) -> StoreConfigRecord:
    """Toggle the global outbound pause switch and record an audit entry."""
    updated = StoreConfigRepository(conn).set_outbound_pause(paused, reason, clock)
    EventsOutboxRepository(conn).append_audit_log(
        actor="system",
        action="set_outbound_pause",
        outcome="paused" if paused else "resumed",
        clock=clock,
        target_id="store_config",
        metadata={"reason": reason, "session_epoch": updated.session_epoch},
    )
    return updated


def reply_payload(
    plan: ClaimedReplyPlan,
    inquiry: IgInquiryRecord | None,
    *,
    outcome: str,
    idempotent_replay: bool,
) -> dict[str, Any]:
    """Build the MCP tool result containing inquiry fields and a plan summary."""
    plan_summary = {
        "inquiry_id": plan.inquiry_id,
        "idempotency_key": plan.idempotency_key,
        "recommended_size": plan.recommended_size,
        "variant_id": plan.variant_id,
        "reply_text": plan.reply_text,
        "cart_permalink": plan.cart_permalink,
        "attribution_token": plan.attribution_token,
        "session_epoch": plan.session_epoch,
        "source_kind": plan.source_kind,
        "sender_reply_target_id": plan.sender_reply_target_id,
        "ig_media_id": plan.ig_media_id,
    }
    inquiry_dump = None if inquiry is None else inquiry.model_dump()
    result: dict[str, Any] = {} if inquiry_dump is None else dict(inquiry_dump)
    result.update(
        {
            "inquiry": inquiry_dump,
            "idempotent_replay": idempotent_replay,
            "outcome": outcome,
            "plan": plan_summary,
        }
    )
    return result
