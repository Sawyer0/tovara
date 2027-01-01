"""Stage 1 DM burst coalescing and SEP-3415 inquiry event emission."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal, cast

from tovara_core.clock import Clock, format_utc
from tovara_core.dispatch.noise_filter import classify_stage1_noise
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    EventsOutboxRepository,
    IgInquiryRecord,
    InquiryNotFoundError,
    InquiryStateConflictError,
    SizingInquiryRepository,
    StoreConfigRepository,
    immediate_transaction,
)


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _inquiry_event_payload(inquiry: IgInquiryRecord) -> dict[str, object]:
    return {
        "inquiry_id": inquiry.inquiry_id,
        "source_kind": inquiry.source_kind,
        "ig_media_id": inquiry.ig_media_id,
        "product_id": inquiry.product_id,
        "coalesced_text": inquiry.coalesced_text,
        "sender_reply_target_id": inquiry.sender_reply_target_id,
        "status": inquiry.status,
        "session_epoch": inquiry.session_epoch,
        "received_at_utc": inquiry.received_at_utc,
    }


def _emit_inquiry_event(conn: sqlite3.Connection, inquiry: IgInquiryRecord, clock: Clock) -> None:
    from tovara_core.events.sep3415_store import enqueue_turnkey_dispatch_if_paid

    payload = _inquiry_event_payload(inquiry)
    record = EventsOutboxRepository(conn).append_mcp_event(
        "ig.sizing_inquiry_received", payload, clock
    )
    enqueue_turnkey_dispatch_if_paid(conn, record, clock, payload)


def _new_inquiry_id() -> str:
    return f"inq_{uuid.uuid4().hex}"


def _fragment_job_id(external_event_id: str) -> str:
    return f"dmfrag:{external_event_id}"


def _duplicate_fragment_inquiry(
    inquiries: SizingInquiryRepository,
    events: EventsOutboxRepository,
    external_event_id: str,
) -> IgInquiryRecord | None:
    marker = events.get_outbox_job(_fragment_job_id(external_event_id))
    if marker is None:
        return None
    try:
        decoded: object = json.loads(marker.payload_json)
    except json.JSONDecodeError:
        return None
    if not isinstance(decoded, dict):
        return None
    inquiry_id = cast(dict[str, object], decoded).get("inquiry_id")
    return inquiries.get_inquiry(inquiry_id) if isinstance(inquiry_id, str) else None


def flush_debouncing_inquiry(
    conn: sqlite3.Connection, inquiry_id: str, clock: Clock
) -> IgInquiryRecord:
    """Finalize a debouncing DM inquiry into awaiting_agent and emit one event."""
    inquiries = SizingInquiryRepository(conn)
    events = EventsOutboxRepository(conn)
    with immediate_transaction(conn):
        current = inquiries.get_inquiry(inquiry_id)
        if current is None:
            raise InquiryNotFoundError(inquiry_id)
        if current.status != "debouncing":
            return current
        deadline_iso = current.debounce_until_utc
        if deadline_iso is not None and clock.now_utc() < _parse_utc(deadline_iso):
            events.enqueue_outbox_job(
                "debounce_flush",
                {"inquiry_id": inquiry_id},
                clock,
                dedupe_key=f"debounce_reschedule:{inquiry_id}:{deadline_iso}",
                run_after_utc=deadline_iso,
            )
            return current
        try:
            updated = inquiries.compare_and_set_inquiry_status(
                inquiry_id, "debouncing", "awaiting_agent", None
            )
        except InquiryStateConflictError:
            latest = inquiries.get_inquiry(inquiry_id)
            if latest is None:
                raise InquiryNotFoundError(inquiry_id) from None
            return latest
        _emit_inquiry_event(conn, updated, clock)
        return updated


def ingest_or_coalesce_inquiry(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    *,
    external_event_id: str,
    source_kind: Literal["comment", "dm"],
    text: str,
    is_brand_sender: bool = False,
    ig_media_id: str | None = None,
    product_id: str | None = None,
    sender_igsid_hash: str | None = None,
    sender_reply_target_id: str | None = None,
    session_epoch: int | None = None,
) -> IgInquiryRecord:
    """Filter, deduplicate, and coalesce one inbound IG inquiry message."""
    inquiries = SizingInquiryRepository(conn)
    events = EventsOutboxRepository(conn)
    existing = inquiries.get_inquiry_by_external_event_id(external_event_id)
    if existing is not None:
        return existing
    if source_kind == "dm":
        duplicate = _duplicate_fragment_inquiry(inquiries, events, external_event_id)
        if duplicate is not None:
            return duplicate
    store = StoreConfigRepository(conn).get()
    epoch = store.session_epoch if session_epoch is None else session_epoch
    now = clock.now_utc()
    now_iso = clock.now_iso()
    is_noise, reason = classify_stage1_noise(text, is_brand_sender)
    base: dict[str, object] = {
        "inquiry_id": _new_inquiry_id(),
        "external_event_id": external_event_id,
        "source_kind": source_kind,
        "ig_media_id": ig_media_id,
        "product_id": product_id,
        "sender_igsid_hash": sender_igsid_hash,
        "sender_reply_target_id": sender_reply_target_id,
        "coalesced_text": text,
        "status_reason": None,
        "session_epoch": epoch,
        "idempotency_key": None,
        "recommended_size": None,
        "variant_id": None,
        "reply_text": None,
        "cart_permalink": None,
        "attribution_token": None,
        "received_at_utc": now_iso,
        "first_received_at_utc": now_iso,
        "debounce_until_utc": None,
        "dispatched_at_utc": None,
    }
    if is_noise:
        return inquiries.create_inquiry(
            IgInquiryRecord.model_validate(
                {**base, "status": "filtered_noise", "status_reason": reason}
            )
        )
    if source_kind == "comment":
        record = IgInquiryRecord.model_validate({**base, "status": "awaiting_agent"})
        with immediate_transaction(conn):
            created = inquiries.create_inquiry(record)
            _emit_inquiry_event(conn, created, clock)
        return created
    active = (
        inquiries.get_active_debouncing_dm(sender_igsid_hash)
        if sender_igsid_hash is not None
        else None
    )
    if active is not None and active.debounce_until_utc is not None:
        active_deadline = _parse_utc(active.debounce_until_utc)
        if now < active_deadline:
            first_at = _parse_utc(active.first_received_at_utc)
            ceiling = first_at + timedelta(milliseconds=settings.max_debounce_ms)
            proposed = now + timedelta(milliseconds=settings.dm_debounce_ms)
            next_until = min(proposed, ceiling)
            if next_until > now:
                combined = f"{active.coalesced_text}\n{text}" if active.coalesced_text else text
                next_iso = format_utc(next_until)
                with immediate_transaction(conn):
                    updated = inquiries.update_debouncing_dm(
                        active.inquiry_id,
                        combined,
                        now_iso,
                        next_iso,
                        external_event_id=None,
                    )
                    if updated is None:
                        raise InquiryNotFoundError(active.inquiry_id)
                    events.enqueue_outbox_job(
                        "debounce_flush",
                        {"inquiry_id": active.inquiry_id, "fragment_event_id": external_event_id},
                        clock,
                        job_id=_fragment_job_id(external_event_id),
                        dedupe_key=f"dm_frag:{external_event_id}",
                        run_after_utc=next_iso,
                    )
                return updated
        flush_debouncing_inquiry(conn, active.inquiry_id, clock)
    debounce_until = min(
        now + timedelta(milliseconds=settings.dm_debounce_ms),
        now + timedelta(milliseconds=settings.max_debounce_ms),
    )
    debounce_iso = format_utc(debounce_until)
    record = IgInquiryRecord.model_validate(
        {**base, "status": "debouncing", "debounce_until_utc": debounce_iso}
    )
    with immediate_transaction(conn):
        created = inquiries.create_inquiry(record)
        events.enqueue_outbox_job(
            "debounce_flush",
            {"inquiry_id": record.inquiry_id},
            clock,
            dedupe_key=f"debounce:{record.inquiry_id}",
            run_after_utc=debounce_iso,
        )
    return created
