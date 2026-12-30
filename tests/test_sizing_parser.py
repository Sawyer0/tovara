"""Tests for deterministic size-table parsing and approval gating."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, cast

import pytest

from tests.clock import ManualClock
from tovara_core.sizing import (
    ProductNotFoundError,
    SizeTableApprovalError,
    SizeTableParseError,
    SizingTableService,
    parse_size_table,
)
from tovara_core.storage import (
    EventsOutboxRepository,
    ShopifyProductRecord,
    ShopifyRepository,
    SizeTableNotFoundError,
    SizingInquiryRepository,
    initialize_schema,
    open_sqlite,
)

_INCH_TABLE_HTML = (
    "<table>"
    "<tr><th>Size</th><th>Chest (in)</th><th>Length (in)</th></tr>"
    "<tr><td>L</td><td>24</td><td>28.5</td></tr>"
    "</table>"
)


def _setup(tmp_path: Path) -> tuple[sqlite3.Connection, ManualClock]:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "tovara.sqlite")
    initialize_schema(conn, clock)
    return conn, clock


def _product(
    product_id: str,
    body_html: str | None = None,
    metafields_json: str = "{}",
) -> ShopifyProductRecord:
    return ShopifyProductRecord(
        product_id=product_id,
        title="Linen Hoodie",
        handle="linen-hoodie",
        body_html=body_html,
        product_type="tops",
        status="active",
        metafields_json=metafields_json,
        published_at_utc="2026-01-01T00:00:00.000Z",
        synced_at_utc="2026-01-01T00:00:00.000Z",
    )


def _load_measurements(raw_json: str) -> dict[str, dict[str, float]]:
    return cast(dict[str, dict[str, float]], json.loads(raw_json))


def test_inch_table_parses_and_stores_unapproved_draft(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    ShopifyRepository(conn).upsert_product(_product("prod_1", _INCH_TABLE_HTML))
    service = SizingTableService(conn, clock)

    direct = parse_size_table(_INCH_TABLE_HTML, {})
    assert direct == {"L": {"chest_cm": 60.96, "length_cm": 72.39}}

    draft = service.extract_draft("prod_1")

    assert draft.status == "draft_parsed"
    assert draft.version == 1
    assert draft.source_kind == "shopify_html"
    assert draft.approved_by is None
    assert draft.approved_at_utc is None
    assert draft.fit_notes is None
    assert draft.ig_media_ids_json == "[]"
    assert draft.created_at_utc == clock.now_iso()
    assert _load_measurements(draft.measurements_json) == {
        "L": {"chest_cm": 60.96, "length_cm": 72.39}
    }
    inquiry_repo = SizingInquiryRepository(conn)
    assert inquiry_repo.get_approved_size_table_for_product("prod_1") is None
    assert inquiry_repo.get_size_table(draft.size_table_id) == draft


def test_extract_draft_missing_product_raises(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    service = SizingTableService(conn, clock)
    with pytest.raises(ProductNotFoundError):
        service.extract_draft("prod_missing")


def test_approval_without_confirmation_is_rejected_without_writes(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    ShopifyRepository(conn).upsert_product(_product("prod_1", _INCH_TABLE_HTML))
    service = SizingTableService(conn, clock)
    draft = service.extract_draft("prod_1")

    with pytest.raises(SizeTableApprovalError):
        service.approve_table(
            draft.size_table_id,
            approved_by="founder@example.com",
            confirm_arm_live_ig=False,
        )

    stored = SizingInquiryRepository(conn).get_size_table(draft.size_table_id)
    assert stored is not None
    assert stored.status == "draft_parsed"
    assert stored.approved_by is None
    assert stored.approved_at_utc is None
    assert EventsOutboxRepository(conn).list_audit_logs() == []


def test_approve_promotes_table_and_records_audit_log(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    ShopifyRepository(conn).upsert_product(_product("prod_1", _INCH_TABLE_HTML))
    service = SizingTableService(conn, clock)
    draft = service.extract_draft("prod_1")
    clock.advance(90)

    approved = service.approve_table(
        draft.size_table_id,
        approved_by="founder@example.com",
        confirm_arm_live_ig=True,
        fit_notes_override="Runs true to size",
        ig_media_ids=["media_1", "media_2"],
    )

    assert approved.status == "approved"
    assert approved.approved_by == "founder@example.com"
    assert approved.approved_at_utc == clock.now_iso()
    assert approved.fit_notes == "Runs true to size"
    assert approved.ig_media_ids_json == json.dumps(["media_1", "media_2"])
    inquiry_repo = SizingInquiryRepository(conn)
    current = inquiry_repo.get_approved_size_table_for_product("prod_1")
    assert current is not None
    assert current.size_table_id == draft.size_table_id

    logs = EventsOutboxRepository(conn).list_audit_logs()
    assert len(logs) == 1
    log = logs[0]
    assert log.actor == "founder@example.com"
    assert log.action == "approve_size_table"
    assert log.outcome == "approved"
    assert log.target_id == draft.size_table_id
    assert log.created_at_utc == clock.now_iso()
    metadata = cast(dict[str, Any], json.loads(log.metadata_json))
    assert metadata == {"product_id": "prod_1", "version": 1}


def test_approve_missing_table_raises_not_found(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    service = SizingTableService(conn, clock)

    with pytest.raises(SizeTableNotFoundError):
        service.approve_table(
            "st_missing", approved_by="founder@example.com", confirm_arm_live_ig=True
        )


def test_second_version_approval_archives_first_version(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    product_repo = ShopifyRepository(conn)
    product_repo.upsert_product(_product("prod_1", _INCH_TABLE_HTML))
    service = SizingTableService(conn, clock)
    first = service.extract_draft("prod_1")
    service.approve_table(first.size_table_id, "founder@example.com", True)
    clock.advance(120)

    second = service.extract_draft("prod_1", raw_techpack_text="Size M — Chest 23 in Length 27 in")
    assert second.version == 2
    assert second.source_kind == "manual_text"
    assert second.status == "draft_parsed"
    assert _load_measurements(second.measurements_json) == {
        "M": {"chest_cm": 58.42, "length_cm": 68.58}
    }

    service.approve_table(second.size_table_id, "founder@example.com", True)
    inquiry_repo = SizingInquiryRepository(conn)
    stored_first = inquiry_repo.get_size_table(first.size_table_id)
    stored_second = inquiry_repo.get_size_table(second.size_table_id)
    assert stored_first is not None and stored_first.status == "archived"
    assert stored_second is not None and stored_second.status == "approved"
    current = inquiry_repo.get_approved_size_table_for_product("prod_1")
    assert current is not None and current.size_table_id == second.size_table_id
    assert len(EventsOutboxRepository(conn).list_audit_logs()) == 2


def test_metafield_parsing_and_source_kind(tmp_path: Path) -> None:
    metafields = {"size_chart": {"L": {"chest": "24 in", "length": "28.5 in"}}}
    assert parse_size_table("", metafields) == {
        "L": {"chest_cm": 60.96, "length_cm": 72.39},
    }
    assert parse_size_table("", {"sizes": "L: Chest 24 in, Length 28.5 in"}) == {
        "L": {"chest_cm": 60.96, "length_cm": 72.39},
    }
    assert parse_size_table("", {"sizes": [{"size": "Medium", "waist": 80}]}) == {
        "M": {"waist_cm": 80.0},
    }
    conn, clock = _setup(tmp_path)
    ShopifyRepository(conn).upsert_product(
        _product("prod_meta", "<p>No table here</p>", json.dumps(metafields))
    )
    service = SizingTableService(conn, clock)
    draft = service.extract_draft("prod_meta")
    assert draft.source_kind == "shopify_metafield"
    assert draft.status == "draft_parsed"


def test_techpack_text_cm_numeric_sizes_aliases_and_mixed_units() -> None:
    techpack = (
        "Small: Chest 22 in, Waist 60 cm\n"
        "2XL: Bust 50 cm, Sleeve 9.5 in\n"
        "3XL: Shoulder 19 in, Hip 100 cm, Inseam 30 in, Rise 12 in\n"
    )
    parsed = parse_size_table("", {}, techpack)
    assert list(parsed) == ["S", "XXL", "XXXL"]
    assert parsed["S"] == {"chest_cm": 55.88, "waist_cm": 60.0}
    assert parsed["XXL"] == {"chest_cm": 50.0, "sleeve_cm": 24.13}
    assert parsed["XXXL"] == {
        "hip_cm": 100.0,
        "inseam_cm": 76.2,
        "rise_cm": 30.48,
        "shoulder_cm": 48.26,
    }
    numeric = parse_size_table(
        "",
        {},
        "Size 28 — Chest 80 cm Length 29.5 in\nSize 32: Chest 90 cm, Length 30 in",
    )
    assert list(numeric) == ["28", "32"]
    assert numeric["28"] == {"chest_cm": 80.0, "length_cm": 74.93}
    assert numeric["32"] == {"chest_cm": 90.0, "length_cm": 76.2}


def test_html_row_local_labels_lists_and_quotes() -> None:
    row_local = "<table><tr><td>L</td><td>Chest 24 in</td><td>Length 28.5 in</td></tr></table>"
    assert parse_size_table(row_local, {}) == {"L": {"chest_cm": 60.96, "length_cm": 72.39}}
    list_html = (
        '<ul><li>XS | Chest 30" | Length 26"</li><li>Medium | Chest 96 cm | Length 70 cm</li></ul>'
    )
    parsed = parse_size_table(list_html, {})
    assert list(parsed) == ["XS", "M"]
    assert parsed["XS"] == {"chest_cm": 76.2, "length_cm": 66.04}
    assert parsed["M"] == {"chest_cm": 96.0, "length_cm": 70.0}


def test_precedence_and_unparseable_input_raises() -> None:
    assert parse_size_table(
        _INCH_TABLE_HTML,
        {"size_chart": {"M": {"chest": "90 cm"}}},
        "L: Chest 96 cm, Length 70 cm",
    ) == {"L": {"chest_cm": 96.0, "length_cm": 70.0}}
    assert parse_size_table(_INCH_TABLE_HTML, {"size_chart": {"M": {"chest": "90 cm"}}}) == {
        "M": {"chest_cm": 90.0}
    }
    assert parse_size_table(_INCH_TABLE_HTML, {"description": "no chart"}) == {
        "L": {"chest_cm": 60.96, "length_cm": 72.39}
    }
    with pytest.raises(SizeTableParseError):
        parse_size_table("<p>Soft linen hoodie</p>", {})
    with pytest.raises(SizeTableParseError):
        parse_size_table("", {"description": "no chart"}, "not a size chart")
