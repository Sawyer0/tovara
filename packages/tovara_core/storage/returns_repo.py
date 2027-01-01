"""Persistence operations for structured return reason records."""

from __future__ import annotations

import sqlite3

from tovara_core.storage._records import insert_record, list_records
from tovara_core.storage.models import ReturnReasonRecord


class ReturnReasonRepository:
    """Idempotent access to Loop Returns and Redo reason rows."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def upsert_return_reason(self, record: ReturnReasonRecord) -> ReturnReasonRecord:
        return insert_record(
            self._conn,
            "return_reasons",
            ReturnReasonRecord,
            record,
            conflict_column="return_reason_id",
        )

    def list_return_reasons(
        self, product_id: str | None = None, order_id: str | None = None
    ) -> list[ReturnReasonRecord]:
        clauses: list[str] = []
        values: list[str] = []
        if product_id is not None:
            clauses.append("product_id = ?")
            values.append(product_id)
        if order_id is not None:
            clauses.append("order_id = ?")
            values.append(order_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM return_reasons{where} ORDER BY created_at_utc, return_reason_id",
            values,
        ).fetchall()
        return list_records(ReturnReasonRecord, rows)
