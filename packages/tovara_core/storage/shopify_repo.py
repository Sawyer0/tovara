"""Shopify catalog, order, fulfillment, and refund repository."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel

from tovara_core.storage.models import (
    ShopifyFulfillmentRecord,
    ShopifyOrderItemRecord,
    ShopifyOrderRecord,
    ShopifyProductRecord,
    ShopifyRefundRecord,
    ShopifyVariantRecord,
)


def _parse[RecordT: BaseModel](model: type[RecordT], row: sqlite3.Row | None) -> RecordT | None:
    return None if row is None else model.model_validate(dict(row))


def _required[RecordT: BaseModel](model: type[RecordT], row: sqlite3.Row | None) -> RecordT:
    parsed = _parse(model, row)
    if parsed is None:
        raise LookupError("expected row from RETURNING statement")
    return parsed


def _values(record: BaseModel) -> tuple[object, ...]:
    return tuple(record.model_dump().values())


def _upsert[RecordT: BaseModel](
    conn: sqlite3.Connection,
    table: str,
    model: type[RecordT],
    conflict_column: str,
    record: BaseModel,
) -> RecordT:
    columns = tuple(model.model_fields)
    names = ", ".join(columns)
    marks = ", ".join("?" for _ in columns)
    updates = ", ".join(
        f"{column} = excluded.{column}" for column in columns if column != conflict_column
    )
    row = conn.execute(
        f"""
        INSERT INTO {table} ({names}) VALUES ({marks})
        ON CONFLICT({conflict_column}) DO UPDATE SET {updates}
        RETURNING *
        """,
        _values(record),
    ).fetchone()
    return _required(model, row)


class ShopifyRepository:
    """Parameterized CRUD for synced Shopify entities."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def upsert_product(self, product: ShopifyProductRecord) -> ShopifyProductRecord:
        return _upsert(self._conn, "shopify_products", ShopifyProductRecord, "product_id", product)

    def get_product(self, product_id: str) -> ShopifyProductRecord | None:
        row = self._conn.execute(
            "SELECT * FROM shopify_products WHERE product_id = ?", (product_id,)
        ).fetchone()
        return _parse(ShopifyProductRecord, row)

    def upsert_variant(self, variant: ShopifyVariantRecord) -> ShopifyVariantRecord:
        return _upsert(self._conn, "shopify_variants", ShopifyVariantRecord, "variant_id", variant)

    def get_variant(self, variant_id: str) -> ShopifyVariantRecord | None:
        row = self._conn.execute(
            "SELECT * FROM shopify_variants WHERE variant_id = ?", (variant_id,)
        ).fetchone()
        return _parse(ShopifyVariantRecord, row)

    def list_variants_for_product(self, product_id: str) -> list[ShopifyVariantRecord]:
        rows = self._conn.execute(
            "SELECT * FROM shopify_variants WHERE product_id = ? ORDER BY variant_id",
            (product_id,),
        ).fetchall()
        return [ShopifyVariantRecord.model_validate(dict(row)) for row in rows]

    def upsert_order(self, order: ShopifyOrderRecord) -> ShopifyOrderRecord:
        return _upsert(self._conn, "shopify_orders", ShopifyOrderRecord, "order_id", order)

    def get_order(self, order_id: str) -> ShopifyOrderRecord | None:
        row = self._conn.execute(
            "SELECT * FROM shopify_orders WHERE order_id = ?", (order_id,)
        ).fetchone()
        return _parse(ShopifyOrderRecord, row)

    def upsert_order_item(self, item: ShopifyOrderItemRecord) -> ShopifyOrderItemRecord:
        return _upsert(
            self._conn,
            "shopify_order_items",
            ShopifyOrderItemRecord,
            "line_item_id",
            item,
        )

    def list_order_items(self, order_id: str) -> list[ShopifyOrderItemRecord]:
        rows = self._conn.execute(
            "SELECT * FROM shopify_order_items WHERE order_id = ? ORDER BY line_item_id",
            (order_id,),
        ).fetchall()
        return [ShopifyOrderItemRecord.model_validate(dict(row)) for row in rows]

    def upsert_fulfillment(self, fulfillment: ShopifyFulfillmentRecord) -> ShopifyFulfillmentRecord:
        return _upsert(
            self._conn,
            "shopify_fulfillments",
            ShopifyFulfillmentRecord,
            "fulfillment_id",
            fulfillment,
        )

    def list_fulfillments(self, order_id: str) -> list[ShopifyFulfillmentRecord]:
        rows = self._conn.execute(
            "SELECT * FROM shopify_fulfillments WHERE order_id = ? ORDER BY fulfillment_id",
            (order_id,),
        ).fetchall()
        return [ShopifyFulfillmentRecord.model_validate(dict(row)) for row in rows]

    def upsert_refund(self, refund: ShopifyRefundRecord) -> ShopifyRefundRecord:
        return _upsert(self._conn, "shopify_refunds", ShopifyRefundRecord, "refund_id", refund)

    def list_refunds(self, order_id: str) -> list[ShopifyRefundRecord]:
        rows = self._conn.execute(
            "SELECT * FROM shopify_refunds WHERE order_id = ? ORDER BY refund_id",
            (order_id,),
        ).fetchall()
        return [ShopifyRefundRecord.model_validate(dict(row)) for row in rows]
