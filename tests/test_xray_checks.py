"""Deterministic tests for packages/tovara_core/xray checks."""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from pathlib import Path

from tests.clock import ManualClock
from tovara_core.clock import format_utc
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    EventsOutboxRepository,
    ReturnReasonRecord,
    ReturnReasonRepository,
    ShopifyFulfillmentRecord,
    ShopifyOrderItemRecord,
    ShopifyOrderRecord,
    ShopifyProductRecord,
    ShopifyRefundRecord,
    ShopifyRepository,
    ShopifyVariantRecord,
    initialize_schema,
    open_sqlite,
)
from tovara_core.xray import (
    ProvenanceEnvelope,
    evaluate_bad_fit_skus,
    evaluate_bracketing_and_fake_vips,
    evaluate_size_curve_cash_trap,
    evaluate_stalled_chargeback_exposure,
    run_all_xray_checks,
)


def _open_store(
    tmp_path: Path,
) -> tuple[sqlite3.Connection, ManualClock, TovaraSettings]:
    clock = ManualClock()
    settings = TovaraSettings(data_dir=tmp_path / "data")
    conn = open_sqlite(tmp_path / "tovara.sqlite")
    initialize_schema(conn, clock, settings=settings)
    return conn, clock, settings


def _iso_days_ago(clock: ManualClock, days: float) -> str:
    return format_utc(clock.now_utc() - timedelta(days=days))


def _build_product(product_id: str, published_at_utc: str | None) -> ShopifyProductRecord:
    return ShopifyProductRecord(
        product_id=product_id,
        title=f"Product {product_id}",
        handle=product_id,
        body_html=None,
        product_type="tops",
        status="active",
        metafields_json="{}",
        published_at_utc=published_at_utc,
        synced_at_utc="2026-01-01T00:00:00.000Z",
    )


def _build_variant(
    variant_id: str,
    product_id: str,
    size_label: str,
    available_qty: int,
    unit_cost_cents: int | None,
    price_cents: int = 8500,
) -> ShopifyVariantRecord:
    return ShopifyVariantRecord(
        variant_id=variant_id,
        numeric_variant_id=variant_id.removeprefix("var_"),
        product_id=product_id,
        sku=f"{product_id}-{size_label}",
        size_label=size_label,
        price_cents=price_cents,
        unit_cost_cents=unit_cost_cents,
        available_qty=available_qty,
        synced_at_utc="2026-01-01T00:00:00.000Z",
    )


def _build_order(
    order_id: str,
    created_at_utc: str,
    total_cents: int,
    *,
    customer_hash: str | None = None,
    financial_status: str = "paid",
    fulfillment_status: str | None = "fulfilled",
    cancelled_at_utc: str | None = None,
) -> ShopifyOrderRecord:
    return ShopifyOrderRecord(
        order_id=order_id,
        order_name=f"#{order_id}",
        customer_hash=customer_hash,
        financial_status=financial_status,
        fulfillment_status=fulfillment_status,
        total_cents=total_cents,
        cart_agent_ref=None,
        cancelled_at_utc=cancelled_at_utc,
        created_at_utc=created_at_utc,
        synced_at_utc=created_at_utc,
    )


def _build_item(
    line_item_id: str,
    order_id: str,
    product_id: str,
    size_label: str,
    quantity: int,
    unit_price_cents: int,
) -> ShopifyOrderItemRecord:
    return ShopifyOrderItemRecord(
        line_item_id=line_item_id,
        order_id=order_id,
        product_id=product_id,
        variant_id=None,
        size_label=size_label,
        quantity=quantity,
        unit_price_cents=unit_price_cents,
    )


def _build_refund(
    refund_id: str,
    order_id: str,
    line_item_id: str | None,
    quantity: int,
    refund_amount_cents: int,
    created_at_utc: str,
) -> ShopifyRefundRecord:
    return ShopifyRefundRecord(
        refund_id=refund_id,
        order_id=order_id,
        line_item_id=line_item_id,
        quantity=quantity,
        refund_amount_cents=refund_amount_cents,
        reason_code="size_exchange",
        created_at_utc=created_at_utc,
    )


def _build_fulfillment(
    fulfillment_id: str,
    order_id: str,
    created_at_utc: str,
    *,
    in_transit_at_utc: str | None = None,
    last_scan_at_utc: str | None = None,
    delivered_at_utc: str | None = None,
) -> ShopifyFulfillmentRecord:
    return ShopifyFulfillmentRecord(
        fulfillment_id=fulfillment_id,
        order_id=order_id,
        carrier="UPS",
        shipment_status="in_transit",
        in_transit_at_utc=in_transit_at_utc,
        last_scan_at_utc=last_scan_at_utc,
        delivered_at_utc=delivered_at_utc,
        created_at_utc=created_at_utc,
    )


def _seed_bracket_and_vip(conn: sqlite3.Connection, clock: ManualClock) -> None:
    repo = ShopifyRepository(conn)
    repo.upsert_product(_build_product("prod_hoodie", _iso_days_ago(clock, 60)))
    old_40 = _iso_days_ago(clock, 40)
    repo.upsert_order(
        _build_order(
            "ord_bracket",
            old_40,
            9000,
            customer_hash="cust_bracket",
            fulfillment_status="fulfilled",
        )
    )
    repo.upsert_order_item(_build_item("li_bracket_m", "ord_bracket", "prod_hoodie", "M", 1, 4500))
    repo.upsert_order_item(
        _build_item("li_bracket_xl", "ord_bracket", "prod_hoodie", "XL", 1, 4500)
    )
    repo.upsert_refund(
        _build_refund("ref_bracket_m", "ord_bracket", "li_bracket_m", 1, 4500, old_40)
    )
    for index in (1, 2):
        order_id = f"ord_vip_{index}"
        repo.upsert_order(
            _build_order(
                order_id,
                old_40,
                10000,
                customer_hash="cust_vip",
                fulfillment_status="fulfilled",
            )
        )
        line_item_id = f"li_vip_{index}"
        repo.upsert_order_item(_build_item(line_item_id, order_id, "prod_hoodie", "L", 1, 10000))
        repo.upsert_refund(
            _build_refund(f"ref_vip_{index}", order_id, line_item_id, 1, 6000, old_40)
        )
    for index in (1, 2):
        repo.upsert_order(
            _build_order(
                f"ord_other_{index}",
                old_40,
                5000,
                customer_hash="cust_other",
                fulfillment_status="fulfilled",
            )
        )


def _seed_stalled_orders(conn: sqlite3.Connection, clock: ManualClock) -> None:
    repo = ShopifyRepository(conn)
    old_9 = _iso_days_ago(clock, 9)
    for index, total_cents in enumerate((5000, 7000, 8000), start=1):
        repo.upsert_order(
            _build_order(
                f"ord_unshipped_{index}",
                old_9,
                total_cents,
                customer_hash=f"cust_{index}",
                fulfillment_status="unfulfilled",
            )
        )
    repo.upsert_order(
        _build_order(
            "ord_scan",
            _iso_days_ago(clock, 20),
            6000,
            customer_hash="cust_scan",
            fulfillment_status="partial",
        )
    )
    repo.upsert_fulfillment(
        _build_fulfillment(
            "ful_scan",
            "ord_scan",
            _iso_days_ago(clock, 12),
            in_transit_at_utc=_iso_days_ago(clock, 10),
            last_scan_at_utc=_iso_days_ago(clock, 8),
        )
    )
    repo.upsert_order(
        _build_order(
            "ord_cancel",
            old_9,
            9999,
            customer_hash="cust_cancel",
            fulfillment_status="unfulfilled",
            cancelled_at_utc=_iso_days_ago(clock, 1),
        )
    )
    repo.upsert_order(
        _build_order(
            "ord_unpaid",
            old_9,
            9999,
            financial_status="pending",
            fulfillment_status="unfulfilled",
        )
    )
    repo.upsert_order(
        _build_order(
            "ord_delivered",
            _iso_days_ago(clock, 20),
            9999,
            fulfillment_status="partial",
        )
    )
    repo.upsert_fulfillment(
        _build_fulfillment(
            "ful_delivered",
            "ord_delivered",
            _iso_days_ago(clock, 12),
            last_scan_at_utc=_iso_days_ago(clock, 8),
            delivered_at_utc=_iso_days_ago(clock, 1),
        )
    )


def test_size_curve_cash_trap_flags_trapped_capital(tmp_path: Path) -> None:
    conn, clock, settings = _open_store(tmp_path)
    try:
        repo = ShopifyRepository(conn)
        repo.upsert_product(_build_product("prod_hoodie", _iso_days_ago(clock, 45)))
        repo.upsert_variant(_build_variant("var_m", "prod_hoodie", "Medium", 0, 3000, 8500))
        repo.upsert_variant(_build_variant("var_xl", "prod_hoodie", "XL", 35, 3000, 8500))

        envelope = evaluate_size_curve_cash_trap(conn, settings, clock)

        assert envelope.check_id == "size_curve_cash_trap"
        assert envelope.confidence == "verified"
        assert envelope.estimated_leak_cents == 105000
        assert envelope.data_basis_flags == []
        assert envelope.sample_size == 1
        assert envelope.sample_floor == 1
        assert len(envelope.evidence) == 1
        entry = envelope.evidence[0]
        assert entry["product_id"] == "prod_hoodie"
        assert entry["variant_id"] == "var_xl"
        assert entry["numeric_variant_id"] == "xl"
        assert entry["size_label"] == "XL"
        assert entry["available_qty"] == 35
        assert entry["unit_cost_cents"] == 3000
        assert entry["price_cents"] == 8500
        assert entry["used_retail_fallback"] is False
        assert entry["trapped_cents"] == 105000
    finally:
        conn.close()


def test_size_curve_cash_trap_retail_fallback_not_zero(tmp_path: Path) -> None:
    conn, clock, settings = _open_store(tmp_path)
    try:
        repo = ShopifyRepository(conn)
        repo.upsert_product(_build_product("prod_slow", _iso_days_ago(clock, 45)))
        repo.upsert_variant(_build_variant("var_m", "prod_slow", "Medium", 0, 2000, 8500))
        repo.upsert_variant(_build_variant("var_xl", "prod_slow", "XL", 40, None, 8500))

        envelope = evaluate_size_curve_cash_trap(conn, settings, clock)

        assert envelope.estimated_leak_cents == 340000
        assert envelope.estimated_leak_cents != 0
        assert envelope.confidence == "lower_bound"
        assert "retail_value_fallback" in envelope.data_basis_flags
        assert envelope.sample_size == 1
        entry = envelope.evidence[0]
        assert entry["unit_cost_cents"] is None
        assert entry["price_cents"] == 8500
        assert entry["used_retail_fallback"] is True
        assert entry["trapped_cents"] == 340000
    finally:
        conn.close()


def test_bad_fit_below_floor_suppresses_leak(tmp_path: Path) -> None:
    conn, clock, settings = _open_store(tmp_path)
    try:
        repo = ShopifyRepository(conn)
        repo.upsert_product(_build_product("prod_fit", _iso_days_ago(clock, 60)))
        repo.upsert_order(
            _build_order(
                "ord_fit",
                _iso_days_ago(clock, 20),
                54000,
                fulfillment_status="fulfilled",
            )
        )
        repo.upsert_order_item(_build_item("li_fit", "ord_fit", "prod_fit", "M", 12, 4500))
        repo.upsert_refund(
            _build_refund("ref_fit", "ord_fit", "li_fit", 6, 27000, _iso_days_ago(clock, 5))
        )

        envelope = evaluate_bad_fit_skus(conn, settings, clock)

        assert envelope.check_id == "bad_fit_high_refund_skus"
        assert envelope.confidence == "insufficient_sample"
        assert envelope.estimated_leak_cents is None
        assert envelope.sample_size == 12
        assert envelope.sample_floor == 20
        assert len(envelope.evidence) == 1
        entry = envelope.evidence[0]
        assert entry["fulfilled_units"] == 12
        assert entry["refunded_units"] == 6
        assert entry["unit_refund_rate"] == 0.5
        assert entry["below_floor"] is True
        assert entry["qualifies"] is False
    finally:
        conn.close()


def test_bad_fit_qualifying_sku_reports_capped_refund_loss(tmp_path: Path) -> None:
    conn, clock, settings = _open_store(tmp_path)
    try:
        repo = ShopifyRepository(conn)
        repo.upsert_product(_build_product("prod_bad", _iso_days_ago(clock, 60)))
        repo.upsert_product(_build_product("prod_good", _iso_days_ago(clock, 60)))
        repo.upsert_order(
            _build_order(
                "ord_bad",
                _iso_days_ago(clock, 20),
                90000,
                fulfillment_status="fulfilled",
            )
        )
        repo.upsert_order_item(_build_item("li_bad", "ord_bad", "prod_bad", "M", 20, 4500))
        repo.upsert_refund(
            _build_refund("ref_bad", "ord_bad", "li_bad", 10, 45000, _iso_days_ago(clock, 5))
        )
        repo.upsert_order(
            _build_order(
                "ord_good",
                _iso_days_ago(clock, 20),
                360000,
                fulfillment_status="fulfilled",
            )
        )
        repo.upsert_order_item(_build_item("li_good", "ord_good", "prod_good", "L", 80, 4500))
        ReturnReasonRepository(conn).upsert_return_reason(
            ReturnReasonRecord(
                return_reason_id="loop_returns:r_bad:li_bad",
                source_provider="loop_returns",
                external_return_id="r_bad",
                order_id="ord_bad",
                order_name="#ord_bad",
                product_id="prod_bad",
                variant_id=None,
                line_item_id="li_bad",
                sku="prod_bad-M",
                raw_reason="Size too small",
                fit_category="too_small",
                outcome="exchange",
                quantity=6,
                created_at_utc=_iso_days_ago(clock, 1),
                synced_at_utc=clock.now_iso(),
            )
        )

        envelope = evaluate_bad_fit_skus(conn, settings, clock)

        assert envelope.confidence == "verified"
        assert envelope.estimated_leak_cents == 45000
        assert envelope.sample_size == 100
        assert envelope.sample_floor == 20
        assert [str(entry["product_id"]) for entry in envelope.evidence] == [
            "prod_bad",
            "prod_good",
        ]
        by_product = {str(entry["product_id"]): entry for entry in envelope.evidence}
        assert by_product["prod_bad"]["qualifies"] is True
        assert by_product["prod_bad"]["refund_amount_cents"] == 45000
        assert by_product["prod_bad"]["fit_reason_breakdown"] == {"too_small": 6}
        assert by_product["prod_bad"]["dominant_fit_reason"] == "too_small"
        assert by_product["prod_bad"]["structured_returns_count"] == 6
        assert envelope.data_basis_flags == ["structured_return_reasons"]
        assert by_product["prod_bad"]["below_floor"] is False
        assert by_product["prod_good"]["qualifies"] is False
        assert by_product["prod_good"]["below_floor"] is False
    finally:
        conn.close()


def test_bracketing_and_fake_vips_are_deterministic(tmp_path: Path) -> None:
    conn, clock, settings = _open_store(tmp_path)
    try:
        _seed_bracket_and_vip(conn, clock)
        ReturnReasonRepository(conn).upsert_return_reason(
            ReturnReasonRecord(
                return_reason_id="redo:r_bracket:li_bracket_m",
                source_provider="redo",
                external_return_id="r_bracket",
                order_id="ord_bracket",
                order_name="#ord_bracket",
                product_id="prod_hoodie",
                variant_id=None,
                line_item_id="li_bracket_m",
                sku="HOODIE-M",
                raw_reason="Runs too large",
                fit_category="too_large",
                outcome="exchange",
                quantity=1,
                created_at_utc=_iso_days_ago(clock, 1),
                synced_at_utc=clock.now_iso(),
            )
        )

        first = evaluate_bracketing_and_fake_vips(conn, settings, clock)
        second = evaluate_bracketing_and_fake_vips(conn, settings, clock)

        assert isinstance(first, ProvenanceEnvelope)
        assert second == first
        assert first.check_id == "bracketing_and_fake_vips"
        assert first.confidence == "verified"
        assert first.estimated_leak_cents == 16500
        assert first.sample_size == 5
        assert first.sample_floor == 1
        evidence_ids = [str(entry["evidence_id"]) for entry in first.evidence]
        assert evidence_ids == [
            "bracketing_order:ord_bracket:prod_hoodie",
            "fake_vip:cust_vip",
        ]
        by_kind = {str(entry["kind"]): entry for entry in first.evidence}
        bracket = by_kind["bracketing_order"]
        assert bracket["order_id"] == "ord_bracket"
        assert bracket["product_id"] == "prod_hoodie"
        assert bracket["sizes"] == ["M", "XL"]
        assert bracket["refund_cents"] == 4500
        assert bracket["two_way_ship_cost_cents"] == 1200
        assert bracket["fit_reasons"] == ["too_large"]
        vip = by_kind["fake_vip"]
        assert vip["customer_hash"] == "cust_vip"
        assert vip["orders_count"] == 2
        assert vip["gross_cents"] == 20000
        assert vip["refund_cents"] == 12000
        assert vip["net_cents"] == 8000
        assert vip["refund_rate"] == 0.6
    finally:
        conn.close()


def test_stalled_chargeback_exposure_unshipped_and_scan_stalled(tmp_path: Path) -> None:
    conn, clock, settings = _open_store(tmp_path)
    try:
        _seed_stalled_orders(conn, clock)

        first = evaluate_stalled_chargeback_exposure(conn, settings, clock)
        second = evaluate_stalled_chargeback_exposure(conn, settings, clock)

        assert second == first
        assert first.check_id == "stalled_chargeback_exposure"
        assert first.confidence == "verified"
        assert first.estimated_leak_cents == 26000
        assert first.sample_size == 5
        assert first.sample_floor == 1
        assert [str(entry["order_id"]) for entry in first.evidence] == [
            "ord_scan",
            "ord_unshipped_1",
            "ord_unshipped_2",
            "ord_unshipped_3",
        ]
        scan_entry = first.evidence[0]
        assert scan_entry["reason"] == "scan_stalled"
        assert abs(float(scan_entry["stall_days"]) - 8.0) < 1e-9
        assert scan_entry["total_cents"] == 6000
        assert scan_entry["promised_ship_days"] == 5
        assert scan_entry["last_scan_at_utc"] == _iso_days_ago(clock, 8)
        unshipped = first.evidence[1:]
        assert all(entry["reason"] == "unshipped_overdue" for entry in unshipped)
        assert all(abs(float(entry["age_days"]) - 9.0) < 1e-9 for entry in unshipped)
        assert all(entry["total_cents"] != 9999 for entry in unshipped)
    finally:
        conn.close()


def test_stalled_chargeback_exposure_flags_fulfilled_but_scan_stalled_order(
    tmp_path: Path,
) -> None:
    conn, clock, settings = _open_store(tmp_path)
    try:
        repo = ShopifyRepository(conn)
        repo.upsert_order(
            _build_order(
                "ord_shipped_stalled",
                _iso_days_ago(clock, 20),
                7500,
                customer_hash="cust_shipped",
                fulfillment_status="fulfilled",
            )
        )
        repo.upsert_fulfillment(
            _build_fulfillment(
                "ful_shipped_stalled",
                "ord_shipped_stalled",
                _iso_days_ago(clock, 12),
                last_scan_at_utc=_iso_days_ago(clock, 7),
                delivered_at_utc=None,
            )
        )
        repo.upsert_order(
            _build_order(
                "ord_delivered_fulfilled",
                _iso_days_ago(clock, 20),
                9000,
                customer_hash="cust_delivered",
                fulfillment_status="fulfilled",
            )
        )
        repo.upsert_fulfillment(
            _build_fulfillment(
                "ful_delivered_fulfilled",
                "ord_delivered_fulfilled",
                _iso_days_ago(clock, 12),
                last_scan_at_utc=_iso_days_ago(clock, 8),
                delivered_at_utc=_iso_days_ago(clock, 1),
            )
        )

        envelope = evaluate_stalled_chargeback_exposure(conn, settings, clock)

        assert envelope.confidence == "verified"
        assert envelope.estimated_leak_cents == 7500
        assert envelope.sample_size == 2
        assert [str(entry["order_id"]) for entry in envelope.evidence] == ["ord_shipped_stalled"]
        entry = envelope.evidence[0]
        assert entry["reason"] == "scan_stalled"
        assert entry["fulfillment_id"] == "ful_shipped_stalled"
        assert entry["total_cents"] == 7500
    finally:
        conn.close()


def test_xray_checks_empty_store_return_insufficient_sample(tmp_path: Path) -> None:
    conn, clock, settings = _open_store(tmp_path)
    try:
        envelopes = [
            evaluate_size_curve_cash_trap(conn, settings, clock),
            evaluate_bracketing_and_fake_vips(conn, settings, clock),
            evaluate_bad_fit_skus(conn, settings, clock),
            evaluate_stalled_chargeback_exposure(conn, settings, clock),
        ]

        assert [envelope.confidence for envelope in envelopes] == [
            "insufficient_sample",
            "insufficient_sample",
            "insufficient_sample",
            "insufficient_sample",
        ]
        assert all(envelope.estimated_leak_cents is None for envelope in envelopes)
        assert all(envelope.sample_size == 0 for envelope in envelopes)
        assert [envelope.sample_floor for envelope in envelopes] == [1, 1, 20, 1]
    finally:
        conn.close()


def test_run_all_xray_checks_order_persistence_and_determinism(tmp_path: Path) -> None:
    conn, clock, settings = _open_store(tmp_path)
    try:
        repo = ShopifyRepository(conn)
        repo.upsert_product(_build_product("prod_trap", _iso_days_ago(clock, 45)))
        repo.upsert_variant(_build_variant("var_trap_m", "prod_trap", "M", 0, 3000, 8500))
        repo.upsert_variant(_build_variant("var_trap_xl", "prod_trap", "XL", 10, 3000, 8500))
        _seed_bracket_and_vip(conn, clock)
        _seed_stalled_orders(conn, clock)

        first = run_all_xray_checks(conn, settings, clock, trigger_kind="scheduled_cron")
        assert [envelope.check_id for envelope in first] == [
            "size_curve_cash_trap",
            "bracketing_and_fake_vips",
            "bad_fit_high_refund_skus",
            "stalled_chargeback_exposure",
        ]
        assert first[0].estimated_leak_cents == 30000
        assert first[1].estimated_leak_cents == 16500
        assert first[3].estimated_leak_cents == 26000

        second = run_all_xray_checks(conn, settings, clock, trigger_kind="manual")
        assert second == first

        outbox = EventsOutboxRepository(conn)
        runs = outbox.list_xray_runs(10)
        assert len(runs) == 2
        latest = outbox.get_latest_xray_run()
        assert latest is not None
        assert latest.trigger_kind == "manual"
        assert latest.window_days == 60
        assert latest.window_clamped_60d == 1
        assert json.loads(latest.findings_json) == [envelope.model_dump() for envelope in second]
        older = runs[1]
        assert older.trigger_kind == "scheduled_cron"
        assert older.window_days == 60
        assert older.window_clamped_60d == 1
        assert json.loads(older.findings_json) == [envelope.model_dump() for envelope in first]
    finally:
        conn.close()
