"""Persist authoritative Meta fetch-back comments and DMs as inquiries."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from typing import Any, Literal, cast

from tovara_core.clock import Clock
from tovara_core.dispatch.coalescer import ingest_or_coalesce_inquiry
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    IgInquiryRecord,
    ShopifyRepository,
    SizingInquiryRepository,
)


def _as_mapping(value: object) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        return cast(Mapping[str, Any], value)
    return None


def _optional_str(value: object) -> str | None:
    if isinstance(value, str) and value:
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None


def _nested_id(value: object) -> str | None:
    mapping = _as_mapping(value)
    if mapping is not None:
        return _optional_str(mapping.get("id"))
    return _optional_str(value)


def _resolve_product_id(conn: sqlite3.Connection, media_id: str | None) -> str | None:
    if media_id is not None:
        inquiries = SizingInquiryRepository(conn)
        for table in inquiries.list_approved_size_tables():
            try:
                decoded: object = json.loads(table.ig_media_ids_json)
            except json.JSONDecodeError:
                continue
            if isinstance(decoded, list):
                media_ids = [str(item) for item in cast(list[Any], decoded)]
                if media_id in media_ids:
                    return table.product_id
    products = ShopifyRepository(conn).list_products()
    if len(products) == 1:
        return products[0].product_id
    return None


def _decode_meta_target(
    payload: Mapping[str, Any], canonical: Mapping[str, Any]
) -> tuple[Literal["comment", "dm"], str, str, str | None, str | None] | None:
    comment_id = _optional_str(payload.get("comment_id"))
    message_id = _optional_str(payload.get("message_id")) or _optional_str(payload.get("mid"))
    if comment_id is not None:
        text_raw = canonical.get("text")
        from_id = _nested_id(canonical.get("from"))
        media_id = _nested_id(canonical.get("media")) or _optional_str(canonical.get("media_id"))
        text = text_raw if isinstance(text_raw, str) else ""
        return "comment", comment_id, text, media_id, from_id
    if message_id is not None:
        text_raw = canonical.get("message")
        if not isinstance(text_raw, str):
            text_raw = canonical.get("text")
        from_id = _nested_id(canonical.get("from"))
        media_id = _nested_id(canonical.get("media"))
        text = text_raw if isinstance(text_raw, str) else ""
        return "dm", message_id, text, media_id, from_id
    return None


def apply_meta_hint(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    payload: Mapping[str, Any],
    canonical: Mapping[str, Any],
) -> IgInquiryRecord | None:
    """Ingest one canonical Meta object; inbound payload text is never used."""
    decoded = _decode_meta_target(payload, canonical)
    if decoded is None:
        return None
    source_kind, external_event_id, text, media_id, from_id = decoded
    sender_hash = (
        hashlib.sha256(from_id.encode("utf-8")).hexdigest() if from_id is not None else None
    )
    sender_reply_target_id = external_event_id if source_kind == "comment" else from_id
    product_id = _resolve_product_id(conn, media_id)
    return ingest_or_coalesce_inquiry(
        conn,
        settings,
        clock,
        external_event_id=external_event_id,
        source_kind=source_kind,
        text=text,
        ig_media_id=media_id,
        product_id=product_id,
        sender_igsid_hash=sender_hash,
        sender_reply_target_id=sender_reply_target_id,
    )
