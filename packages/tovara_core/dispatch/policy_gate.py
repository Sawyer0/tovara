"""Deterministic Stage 2/3 pre-flight policy gate and dispatch transitions."""

from __future__ import annotations

import secrets
import sqlite3
from collections.abc import Mapping
from datetime import timedelta
from typing import Literal

from tovara_core.clock import Clock, format_utc
from tovara_core.dispatch import (
    ClaimedReplyPlan,
    PolicyRejectionError,
    check_grounding,
    check_inquiry_gates,
    check_reply_content,
    check_store_gates,
    check_variant,
    plan_from_record,
)
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    EventsOutboxRepository,
    IgInquiryRecord,
    InquiryNotFoundError,
    InquiryStateConflictError,
    SizingInquiryRepository,
    StoreConfigRecord,
    StoreConfigRepository,
    immediate_transaction,
)


def _check_comment_pacing(
    inquiries: SizingInquiryRepository,
    inquiry: IgInquiryRecord,
    settings: TovaraSettings,
    clock: Clock,
) -> None:
    if inquiry.source_kind != "comment":
        return
    since_utc = format_utc(clock.now_utc() - timedelta(hours=1))
    if inquiries.count_dispatched_comments_since(since_utc) >= settings.meta_comment_hourly_cap:
        raise PolicyRejectionError("COMMENT_RATE_LIMITED", "Meta comment hourly cap reached")


def _resolve_shop_domain(store: StoreConfigRecord) -> str:
    if not store.shop_domain:
        raise PolicyRejectionError("SHOP_DOMAIN_MISSING", "store shop_domain is missing")
    domain = store.shop_domain.strip()
    for prefix in ("https://", "http://"):
        if domain.lower().startswith(prefix):
            domain = domain[len(prefix) :]
    domain = domain.rstrip("/")
    if not domain:
        raise PolicyRejectionError("SHOP_DOMAIN_MISSING", "store shop_domain is empty")
    return domain


def validate_and_claim_sizing_reply(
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
    session_epoch: int | None = None,
) -> ClaimedReplyPlan:
    """Validate all deterministic policy gates and atomically claim dispatching."""
    inquiries = SizingInquiryRepository(conn)
    stores = StoreConfigRepository(conn)
    existing = inquiries.get_inquiry_by_idempotency_key(idempotency_key)
    if existing is not None:
        if existing.inquiry_id != inquiry_id:
            raise PolicyRejectionError(
                "IDEMPOTENCY_CONFLICT", "idempotency_key belongs to another inquiry"
            )
        if existing.status in ("dispatching", "replied", "uncertain_escalated"):
            return plan_from_record(existing, idempotent_replay=True)
    store = stores.get()
    check_store_gates(store)
    inquiry = inquiries.get_inquiry(inquiry_id)
    if inquiry is None:
        raise PolicyRejectionError("INQUIRY_NOT_FOUND", f"inquiry {inquiry_id} not found")
    check_inquiry_gates(store, inquiry, session_epoch)
    check_reply_content(reply_text, inquiry, clock)
    check_grounding(inquiries, inquiry, recommended_size, cited_measurements_cm)
    variant = check_variant(conn, inquiry, variant_id)
    _check_comment_pacing(inquiries, inquiry, settings, clock)
    shop_domain = _resolve_shop_domain(store)
    attribution_token = f"attr_{secrets.token_hex(16)}"
    cart_permalink = (
        f"https://{shop_domain}/cart/{variant.numeric_variant_id}:1"
        f"?attributes[_agent_ref]={attribution_token}&utm_source=tovara_ig"
    )
    with immediate_transaction(conn):
        claimed = inquiries.claim_inquiry_for_dispatch(
            inquiry_id,
            store.session_epoch,
            idempotency_key,
            recommended_size,
            variant_id,
            reply_text,
            cart_permalink,
            attribution_token,
        )
        if claimed is None:
            raise PolicyRejectionError("INQUIRY_STATE_CONFLICT", "inquiry claim CAS failed")
        stores.update_fields(
            {"replies_used_this_period": store.replies_used_this_period + 1}, clock
        )
    return plan_from_record(claimed, idempotent_replay=False)


def finalize_reply_dispatch(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    *,
    inquiry_id: str,
    idempotency_key: str,
    outcome: Literal[
        "success", "pre_connect", "rate_limited", "post_connect_5xx", "timeout", "client_4xx"
    ],
    status_code: int | None = None,
    error_message: str | None = None,
) -> IgInquiryRecord:
    """Apply the terminal or rollback transition after one Meta dispatch attempt."""
    del settings
    inquiries = SizingInquiryRepository(conn)
    stores = StoreConfigRepository(conn)
    events = EventsOutboxRepository(conn)
    inquiry = inquiries.get_inquiry(inquiry_id)
    if inquiry is None:
        raise InquiryNotFoundError(inquiry_id)
    if inquiry.idempotency_key != idempotency_key:
        raise PolicyRejectionError("IDEMPOTENCY_MISMATCH", "idempotency_key mismatch")
    if inquiry.status != "dispatching":
        return inquiry
    if outcome == "success":
        return inquiries.update_inquiry_status(
            inquiry_id, "replied", None, clock, dispatched_at=True
        )
    if outcome in ("pre_connect", "rate_limited", "client_4xx"):
        # Pre-connect failures, HTTP 429, and non-transmitted client 4xx roll back safely.
        reason = f"dispatch_rolled_back:{outcome}"
        with immediate_transaction(conn):
            try:
                updated = inquiries.compare_and_set_inquiry_status(
                    inquiry_id, "dispatching", "awaiting_agent", reason
                )
            except InquiryStateConflictError:
                latest = inquiries.get_inquiry(inquiry_id)
                if latest is None:
                    raise InquiryNotFoundError(inquiry_id) from None
                return latest
            store = stores.get()
            stores.update_fields(
                {"replies_used_this_period": max(0, store.replies_used_this_period - 1)}, clock
            )
            return updated
    reason = outcome if status_code is None else f"{outcome}:{status_code}"
    with immediate_transaction(conn):
        try:
            inquiries.compare_and_set_inquiry_status(
                inquiry_id, "dispatching", "uncertain_escalated", reason
            )
        except InquiryStateConflictError:
            latest = inquiries.get_inquiry(inquiry_id)
            if latest is None:
                raise InquiryNotFoundError(inquiry_id) from None
            return latest
        updated = inquiries.update_inquiry_status(
            inquiry_id, "uncertain_escalated", reason, clock, dispatched_at=True
        )
        events.enqueue_outbox_job(
            "deliver_mcp_webhook",
            {
                "event_name": "ig.sizing_reply_uncertain",
                "inquiry_id": inquiry_id,
                "outcome": outcome,
                "status_code": status_code,
                "error": error_message,
            },
            clock,
            dedupe_key=f"uncertain_escalation:{inquiry_id}",
        )
        events.append_audit_log(
            actor="system",
            action="escalate_ig_inquiry",
            outcome="uncertain_escalated",
            clock=clock,
            target_id=inquiry_id,
            metadata={"outcome": outcome, "status_code": status_code},
        )
        return updated
