"""Shopify catalog, order, fulfillment, and refund repository."""

from __future__ import annotations

import sqlite3

from tovara_core.storage._records import insert_record, list_records, parse_record
from tovara_core.storage.models import (
    ShopifyFulfillmentRecord,
    ShopifyOrderItemRecord,
    ShopifyOrderRecord,
    ShopifyProductRecord,
    ShopifyRefundRecord,
    ShopifyVariantRecord,
)


class ShopifyRepository:
    """Parameterized CRUD for synced Shopify entities."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def upsert_product(self, product: ShopifyProductRecord) -> ShopifyProductRecord:
        return insert_record(
            self._conn,
            "shopify_products",
            ShopifyProductRecord,
            product,
            conflict_column="product_id",
        )

    def get_product(self, product_id: str) -> ShopifyProductRecord | None:
        row = self._conn.execute(
            "SELECT * FROM shopify_products WHERE product_id = ?", (product_id,)
        ).fetchone()
        return parse_record(ShopifyProductRecord, row)

    def list_products(self) -> list[ShopifyProductRecord]:
        rows = self._conn.execute("SELECT * FROM shopify_products ORDER BY product_id").fetchall()
        return list_records(ShopifyProductRecord, rows)

    def upsert_variant(self, variant: ShopifyVariantRecord) -> ShopifyVariantRecord:
        return insert_record(
            self._conn,
            "shopify_variants",
            ShopifyVariantRecord,
            variant,
            conflict_column="variant_id",
        )

    def get_variant(self, variant_id: str) -> ShopifyVariantRecord | None:
        row = self._conn.execute(
            "SELECT * FROM shopify_variants WHERE variant_id = ?", (variant_id,)
        ).fetchone()
        return parse_record(ShopifyVariantRecord, row)

    def list_variants(self, product_id: str | None = None) -> list[ShopifyVariantRecord]:
        if product_id is None:
            rows = self._conn.execute(
                "SELECT * FROM shopify_variants ORDER BY product_id, variant_id"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM shopify_variants WHERE product_id = ? ORDER BY variant_id",
                (product_id,),
            ).fetchall()
        return list_records(ShopifyVariantRecord, rows)

    def list_variants_for_product(self, product_id: str) -> list[ShopifyVariantRecord]:
        return self.list_variants(product_id)

    def upsert_order(self, order: ShopifyOrderRecord) -> ShopifyOrderRecord:
        return insert_record(
            self._conn,
            "shopify_orders",
            ShopifyOrderRecord,
            order,
            conflict_column="order_id",
        )

    def get_order(self, order_id: str) -> ShopifyOrderRecord | None:
        row = self._conn.execute(
            "SELECT * FROM shopify_orders WHERE order_id = ?", (order_id,)
        ).fetchone()
        return parse_record(ShopifyOrderRecord, row)

    def list_orders(self) -> list[ShopifyOrderRecord]:
        rows = self._conn.execute(
            "SELECT * FROM shopify_orders ORDER BY created_at_utc, order_id"
        ).fetchall()
        return list_records(ShopifyOrderRecord, rows)

    def upsert_order_item(self, item: ShopifyOrderItemRecord) -> ShopifyOrderItemRecord:
        return insert_record(
            self._conn,
            "shopify_order_items",
            ShopifyOrderItemRecord,
            item,
            conflict_column="line_item_id",
        )

    def list_order_items(self, order_id: str | None = None) -> list[ShopifyOrderItemRecord]:
        if order_id is None:
            rows = self._conn.execute(
                "SELECT * FROM shopify_order_items ORDER BY order_id, line_item_id"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM shopify_order_items WHERE order_id = ? ORDER BY line_item_id",
                (order_id,),
            ).fetchall()
        return list_records(ShopifyOrderItemRecord, rows)

    def upsert_fulfillment(self, fulfillment: ShopifyFulfillmentRecord) -> ShopifyFulfillmentRecord:
        return insert_record(
            self._conn,
            "shopify_fulfillments",
            ShopifyFulfillmentRecord,
            fulfillment,
            conflict_column="fulfillment_id",
        )

    def list_fulfillments(self, order_id: str | None = None) -> list[ShopifyFulfillmentRecord]:
        if order_id is None:
            rows = self._conn.execute(
                "SELECT * FROM shopify_fulfillments ORDER BY order_id, fulfillment_id"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM shopify_fulfillments WHERE order_id = ? ORDER BY fulfillment_id",
                (order_id,),
            ).fetchall()
        return list_records(ShopifyFulfillmentRecord, rows)

    def upsert_refund(self, refund: ShopifyRefundRecord) -> ShopifyRefundRecord:
        return insert_record(
            self._conn,
            "shopify_refunds",
            ShopifyRefundRecord,
            refund,
            conflict_column="refund_id",
        )

    def list_refunds(self, order_id: str | None = None) -> list[ShopifyRefundRecord]:
        if order_id is None:
            rows = self._conn.execute(
                "SELECT * FROM shopify_refunds ORDER BY order_id, refund_id"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM shopify_refunds WHERE order_id = ? ORDER BY refund_id",
                (order_id,),
            ).fetchall()
        return list_records(ShopifyRefundRecord, rows)
