"""Versioned SKU size-table extraction and explicit approval service."""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any, Literal, cast

from tovara_core.clock import Clock
from tovara_core.sizing.parser import SizeTableParseError, parse_size_table
from tovara_core.storage import (
    EventsOutboxRepository,
    ShopifyRepository,
    SizeTableNotFoundError,
    SizingInquiryRepository,
    SkuSizeTableRecord,
)

_SourceKind = Literal["shopify_html", "shopify_metafield", "manual_text"]


class ProductNotFoundError(LookupError):
    """Raised when a product id is absent from the synced Shopify catalog."""


class SizeTableApprovalError(ValueError):
    """Raised when live Instagram reply arming is not explicitly confirmed."""


def _parse_metafields_json(raw: str) -> dict[str, Any]:
    try:
        decoded: Any = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return cast(dict[str, Any], decoded) if isinstance(decoded, dict) else {}


def _parse_with_source(
    body_html: str,
    metafields: dict[str, Any],
    raw_techpack_text: str | None,
) -> tuple[dict[str, dict[str, float]], _SourceKind]:
    if raw_techpack_text is not None and raw_techpack_text.strip():
        try:
            return parse_size_table("", {}, raw_techpack_text), "manual_text"
        except SizeTableParseError:
            pass
    if metafields:
        try:
            return parse_size_table("", metafields, None), "shopify_metafield"
        except SizeTableParseError:
            pass
    return parse_size_table(body_html, metafields, raw_techpack_text), "shopify_html"


class SizingTableService:
    """Extract draft size tables and promote them through explicit approval."""

    def __init__(self, conn: sqlite3.Connection, clock: Clock) -> None:
        self._conn = conn
        self._clock = clock
        self._inquiry_repo = SizingInquiryRepository(conn)
        self._shopify_repo = ShopifyRepository(conn)
        self._events_repo = EventsOutboxRepository(conn)

    def extract_draft(
        self,
        product_id: str,
        raw_techpack_text: str | None = None,
        ig_media_ids: list[str] | None = None,
    ) -> SkuSizeTableRecord:
        product = self._shopify_repo.get_product(product_id)
        if product is None:
            raise ProductNotFoundError(product_id)
        metafields = _parse_metafields_json(product.metafields_json)
        body_html = product.body_html or ""
        measurements, source_kind = _parse_with_source(body_html, metafields, raw_techpack_text)
        existing = self._inquiry_repo.list_size_tables_for_product(product_id)
        version = max((table.version for table in existing), default=0) + 1
        table = SkuSizeTableRecord(
            size_table_id=f"st_{uuid.uuid4().hex}",
            product_id=product_id,
            version=version,
            status="draft_parsed",
            source_kind=source_kind,
            fit_notes=None,
            measurements_json=json.dumps(measurements, sort_keys=True),
            ig_media_ids_json=json.dumps(ig_media_ids or []),
            approved_by=None,
            approved_at_utc=None,
            created_at_utc=self._clock.now_iso(),
        )
        return self._inquiry_repo.create_size_table(table)

    def approve_table(
        self,
        size_table_id: str,
        approved_by: str,
        confirm_arm_live_ig: bool,
        fit_notes_override: str | None = None,
        ig_media_ids: list[str] | None = None,
    ) -> SkuSizeTableRecord:
        if confirm_arm_live_ig is not True:
            raise SizeTableApprovalError(
                "approve_table requires confirm_arm_live_ig=True to arm live IG replies"
            )
        existing = self._inquiry_repo.get_size_table(size_table_id)
        if existing is None:
            raise SizeTableNotFoundError(size_table_id)
        updated = self._inquiry_repo.approve_size_table(
            size_table_id,
            approved_by,
            self._clock,
            fit_notes_override,
            ig_media_ids,
        )
        self._events_repo.append_audit_log(
            actor=approved_by,
            action="approve_size_table",
            outcome="approved",
            clock=self._clock,
            target_id=size_table_id,
            metadata={"product_id": updated.product_id, "version": updated.version},
        )
        return updated
