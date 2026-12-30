"""Additional inquiry DEBOUNCE, dispatch CAS, pacing, and approved-table queries."""

from __future__ import annotations

import sqlite3

from tovara_core.storage._records import list_records, parse_record
from tovara_core.storage.models import IgInquiryRecord, SkuSizeTableRecord


class SizingInquiryOpsMixin:
    """Query and CAS operations mixed into SizingInquiryRepository."""

    _conn: sqlite3.Connection

    def get_inquiry_by_idempotency_key(self, idempotency_key: str) -> IgInquiryRecord | None:
        row = self._conn.execute(
            "SELECT * FROM ig_inquiries WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        return parse_record(IgInquiryRecord, row)

    def get_active_debouncing_dm(self, sender_igsid_hash: str) -> IgInquiryRecord | None:
        row = self._conn.execute(
            """
            SELECT * FROM ig_inquiries
            WHERE source_kind = 'dm' AND sender_igsid_hash = ? AND status = 'debouncing'
            ORDER BY received_at_utc DESC, inquiry_id DESC LIMIT 1
            """,
            (sender_igsid_hash,),
        ).fetchone()
        return parse_record(IgInquiryRecord, row)

    def update_debouncing_dm(
        self,
        inquiry_id: str,
        coalesced_text: str,
        received_at_utc: str,
        debounce_until_utc: str,
        external_event_id: str | None = None,
    ) -> IgInquiryRecord | None:
        row = self._conn.execute(
            """
            UPDATE ig_inquiries
            SET coalesced_text = ?, received_at_utc = ?, debounce_until_utc = ?,
                external_event_id = COALESCE(?, external_event_id)
            WHERE inquiry_id = ? AND status = 'debouncing'
            RETURNING *
            """,
            (
                coalesced_text,
                received_at_utc,
                debounce_until_utc,
                external_event_id,
                inquiry_id,
            ),
        ).fetchone()
        return parse_record(IgInquiryRecord, row)

    def claim_inquiry_for_dispatch(
        self,
        inquiry_id: str,
        session_epoch: int,
        idempotency_key: str,
        recommended_size: str,
        variant_id: str,
        reply_text: str,
        cart_permalink: str,
        attribution_token: str,
    ) -> IgInquiryRecord | None:
        row = self._conn.execute(
            """
            UPDATE ig_inquiries
            SET status = 'dispatching', idempotency_key = ?, recommended_size = ?,
                variant_id = ?, reply_text = ?, cart_permalink = ?, attribution_token = ?
            WHERE inquiry_id = ? AND status = 'awaiting_agent' AND session_epoch = ?
            RETURNING *
            """,
            (
                idempotency_key,
                recommended_size,
                variant_id,
                reply_text,
                cart_permalink,
                attribution_token,
                inquiry_id,
                session_epoch,
            ),
        ).fetchone()
        return parse_record(IgInquiryRecord, row)

    def count_dispatched_comments_since(self, since_utc: str) -> int:
        row = self._conn.execute(
            """
            SELECT COUNT(*) FROM ig_inquiries
            WHERE source_kind = 'comment'
              AND status IN ('dispatching', 'replied', 'uncertain_escalated')
              AND dispatched_at_utc IS NOT NULL AND dispatched_at_utc >= ?
            """,
            (since_utc,),
        ).fetchone()
        return 0 if row is None else int(row[0])

    def list_approved_size_tables(self) -> list[SkuSizeTableRecord]:
        rows = self._conn.execute(
            """
            SELECT * FROM sku_size_tables
            WHERE status = 'approved' ORDER BY product_id, version DESC
            """
        ).fetchall()
        return list_records(SkuSizeTableRecord, rows)
