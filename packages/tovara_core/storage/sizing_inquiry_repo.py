"""Size table, IG inquiry state machine, and attribution repository."""

from __future__ import annotations

import json
import sqlite3

from pydantic import BaseModel

from tovara_core.clock import Clock
from tovara_core.storage.connection import immediate_transaction
from tovara_core.storage.models import (
    AttributionRecord,
    IgInquiryRecord,
    InquiryStatus,
    SkuSizeTableRecord,
)


class SizeTableNotFoundError(LookupError):
    """Raised when a size table id does not exist."""


class InquiryNotFoundError(LookupError):
    """Raised when an inquiry id does not exist."""


class InquiryStateConflictError(LookupError):
    """Raised when an inquiry CAS transition does not match the expected status."""


def _parse[RecordT: BaseModel](model: type[RecordT], row: sqlite3.Row | None) -> RecordT | None:
    return None if row is None else model.model_validate(dict(row))


def _required[RecordT: BaseModel](model: type[RecordT], row: sqlite3.Row | None) -> RecordT:
    parsed = _parse(model, row)
    if parsed is None:
        raise LookupError("expected row from RETURNING statement")
    return parsed


def _values(record: BaseModel) -> tuple[object, ...]:
    return tuple(record.model_dump().values())


def _insert_row[RecordT: BaseModel](
    conn: sqlite3.Connection,
    table: str,
    model: type[RecordT],
    record: BaseModel,
    conflict_column: str | None = None,
) -> sqlite3.Row | None:
    columns = tuple(model.model_fields)
    names = ", ".join(columns)
    marks = ", ".join("?" for _ in columns)
    sql = f"INSERT INTO {table} ({names}) VALUES ({marks})"
    if conflict_column is not None:
        updates = ", ".join(
            f"{column} = excluded.{column}" for column in columns if column != conflict_column
        )
        sql += f" ON CONFLICT({conflict_column}) DO UPDATE SET {updates}"
    return conn.execute(sql + " RETURNING *", _values(record)).fetchone()


class SizingInquiryRepository:
    """Persistence for sku_size_tables, ig_inquiries, and attributions."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create_size_table(self, table: SkuSizeTableRecord) -> SkuSizeTableRecord:
        row = _insert_row(self._conn, "sku_size_tables", SkuSizeTableRecord, table)
        return _required(SkuSizeTableRecord, row)

    def get_size_table(self, size_table_id: str) -> SkuSizeTableRecord | None:
        row = self._conn.execute(
            "SELECT * FROM sku_size_tables WHERE size_table_id = ?", (size_table_id,)
        ).fetchone()
        return _parse(SkuSizeTableRecord, row)

    def list_size_tables_for_product(self, product_id: str) -> list[SkuSizeTableRecord]:
        rows = self._conn.execute(
            "SELECT * FROM sku_size_tables WHERE product_id = ? ORDER BY version DESC",
            (product_id,),
        ).fetchall()
        return [SkuSizeTableRecord.model_validate(dict(row)) for row in rows]

    def get_approved_size_table_for_product(self, product_id: str) -> SkuSizeTableRecord | None:
        row = self._conn.execute(
            """
            SELECT * FROM sku_size_tables
            WHERE product_id = ? AND status = 'approved'
            ORDER BY version DESC LIMIT 1
            """,
            (product_id,),
        ).fetchone()
        return _parse(SkuSizeTableRecord, row)

    def approve_size_table(
        self,
        size_table_id: str,
        approved_by: str,
        clock: Clock,
        fit_notes_override: str | None = None,
        ig_media_ids: list[str] | None = None,
    ) -> SkuSizeTableRecord:
        media_json = None if ig_media_ids is None else json.dumps(ig_media_ids)
        with immediate_transaction(self._conn):
            row = self._conn.execute(
                "SELECT * FROM sku_size_tables WHERE size_table_id = ?", (size_table_id,)
            ).fetchone()
            if row is None:
                raise SizeTableNotFoundError(size_table_id)
            target = SkuSizeTableRecord.model_validate(dict(row))
            self._conn.execute(
                """
                UPDATE sku_size_tables SET status = 'archived'
                WHERE product_id = ? AND size_table_id <> ? AND status = 'approved'
                """,
                (target.product_id, size_table_id),
            )
            updated = self._conn.execute(
                """
                UPDATE sku_size_tables
                SET status = 'approved', approved_by = ?, approved_at_utc = ?,
                    fit_notes = COALESCE(?, fit_notes),
                    ig_media_ids_json = COALESCE(?, ig_media_ids_json)
                WHERE size_table_id = ? RETURNING *
                """,
                (approved_by, clock.now_iso(), fit_notes_override, media_json, size_table_id),
            ).fetchone()
        return _required(SkuSizeTableRecord, updated)

    def create_inquiry(self, inquiry: IgInquiryRecord) -> IgInquiryRecord:
        row = _insert_row(self._conn, "ig_inquiries", IgInquiryRecord, inquiry)
        return _required(IgInquiryRecord, row)

    def get_inquiry(self, inquiry_id: str) -> IgInquiryRecord | None:
        row = self._conn.execute(
            "SELECT * FROM ig_inquiries WHERE inquiry_id = ?", (inquiry_id,)
        ).fetchone()
        return _parse(IgInquiryRecord, row)

    def get_inquiry_by_external_event_id(self, external_event_id: str) -> IgInquiryRecord | None:
        row = self._conn.execute(
            "SELECT * FROM ig_inquiries WHERE external_event_id = ?", (external_event_id,)
        ).fetchone()
        return _parse(IgInquiryRecord, row)

    def get_inquiry_by_attribution_token(self, attribution_token: str) -> IgInquiryRecord | None:
        row = self._conn.execute(
            "SELECT * FROM ig_inquiries WHERE attribution_token = ?", (attribution_token,)
        ).fetchone()
        return _parse(IgInquiryRecord, row)

    def update_inquiry_status(
        self,
        inquiry_id: str,
        status: InquiryStatus,
        status_reason: str | None,
        clock: Clock,
        *,
        dispatched_at: bool = False,
    ) -> IgInquiryRecord:
        if dispatched_at:
            row = self._conn.execute(
                """
                UPDATE ig_inquiries
                SET status = ?, status_reason = ?, dispatched_at_utc = ?
                WHERE inquiry_id = ? RETURNING *
                """,
                (status, status_reason, clock.now_iso(), inquiry_id),
            ).fetchone()
        else:
            row = self._conn.execute(
                """
                UPDATE ig_inquiries SET status = ?, status_reason = ?
                WHERE inquiry_id = ? RETURNING *
                """,
                (status, status_reason, inquiry_id),
            ).fetchone()
        if row is None:
            raise InquiryNotFoundError(inquiry_id)
        return IgInquiryRecord.model_validate(dict(row))

    def compare_and_set_inquiry_status(
        self,
        inquiry_id: str,
        expected_status: InquiryStatus,
        new_status: InquiryStatus,
        status_reason: str | None,
        clock: Clock,
    ) -> IgInquiryRecord:
        del clock
        row = self._conn.execute(
            """
            UPDATE ig_inquiries SET status = ?, status_reason = ?
            WHERE inquiry_id = ? AND status = ? RETURNING *
            """,
            (new_status, status_reason, inquiry_id, expected_status),
        ).fetchone()
        if row is None:
            raise InquiryStateConflictError(
                f"inquiry {inquiry_id} missing or not in status {expected_status}"
            )
        return IgInquiryRecord.model_validate(dict(row))

    def upsert_attribution(self, attribution: AttributionRecord) -> AttributionRecord:
        row = _insert_row(
            self._conn,
            "attributions",
            AttributionRecord,
            attribution,
            conflict_column="attribution_token",
        )
        return _required(AttributionRecord, row)

    def get_attribution(self, attribution_token: str) -> AttributionRecord | None:
        row = self._conn.execute(
            "SELECT * FROM attributions WHERE attribution_token = ?", (attribution_token,)
        ).fetchone()
        return _parse(AttributionRecord, row)
