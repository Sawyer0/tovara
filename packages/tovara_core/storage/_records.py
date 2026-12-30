"""Shared row parsing and parameterized insert/upsert helpers for repositories."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel


def parse_record[RecordT: BaseModel](
    model: type[RecordT], row: sqlite3.Row | None
) -> RecordT | None:
    """Validate one optional SQLite row into a typed record."""
    return None if row is None else model.model_validate(dict(row))


def required_record[RecordT: BaseModel](model: type[RecordT], row: sqlite3.Row | None) -> RecordT:
    """Validate a row returned by a RETURNING clause, raising when absent."""
    parsed = parse_record(model, row)
    if parsed is None:
        raise LookupError("expected row from RETURNING statement")
    return parsed


def list_records[RecordT: BaseModel](
    model: type[RecordT], rows: list[sqlite3.Row]
) -> list[RecordT]:
    """Validate a list of SQLite rows into typed records."""
    return [model.model_validate(dict(row)) for row in rows]


def record_values(record: BaseModel) -> tuple[object, ...]:
    """Return column values in model field declaration order."""
    return tuple(record.model_dump().values())


def insert_record[RecordT: BaseModel](
    conn: sqlite3.Connection,
    table: str,
    model: type[RecordT],
    record: BaseModel,
    *,
    conflict_column: str | None = None,
) -> RecordT:
    """Insert or upsert a record and return the persisted row."""
    columns = tuple(model.model_fields)
    names = ", ".join(columns)
    marks = ", ".join("?" for _ in columns)
    sql = f"INSERT INTO {table} ({names}) VALUES ({marks})"
    if conflict_column is not None:
        updates = ", ".join(
            f"{column} = excluded.{column}" for column in columns if column != conflict_column
        )
        sql += f" ON CONFLICT({conflict_column}) DO UPDATE SET {updates}"
    row = conn.execute(sql + " RETURNING *", record_values(record)).fetchone()
    return required_record(model, row)
