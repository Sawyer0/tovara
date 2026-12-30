"""Repository and schema tests for tovara_core.storage."""

from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from tests.clock import ManualClock
from tovara_core.storage import (
    TABLE_NAMES,
    AttributionRecord,
    EventsOutboxRepository,
    IgInquiryRecord,
    InquiryNotFoundError,
    InquiryStateConflictError,
    OutboxJobRecord,
    ShopifyFulfillmentRecord,
    ShopifyOrderItemRecord,
    ShopifyOrderRecord,
    ShopifyProductRecord,
    ShopifyRefundRecord,
    ShopifyRepository,
    ShopifyVariantRecord,
    SizeTableNotFoundError,
    SizingInquiryRepository,
    SkuSizeTableRecord,
    StoreConfigRepository,
    initialize_schema,
    open_sqlite,
)


def _setup(tmp_path: Path) -> tuple[sqlite3.Connection, ManualClock]:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "tovara.sqlite")
    initialize_schema(conn, clock)
    return conn, clock


def _product(product_id: str, title: str = "Linen Shirt") -> ShopifyProductRecord:
    return ShopifyProductRecord(
        product_id=product_id,
        title=title,
        handle="linen-shirt",
        body_html="<p>Shirt</p>",
        product_type="tops",
        status="active",
        metafields_json="{}",
        published_at_utc="2026-01-01T00:00:00.000Z",
        synced_at_utc="2026-01-01T00:00:00.000Z",
    )


def _order(order_id: str) -> ShopifyOrderRecord:
    return ShopifyOrderRecord(
        order_id=order_id,
        order_name="#1001",
        customer_hash="cust_hash",
        financial_status="paid",
        fulfillment_status="unfulfilled",
        total_cents=4500,
        cart_agent_ref="agent_ref",
        cancelled_at_utc=None,
        created_at_utc="2026-01-02T00:00:00.000Z",
        synced_at_utc="2026-01-02T00:00:00.000Z",
    )


def _size_table(size_table_id: str, version: int) -> SkuSizeTableRecord:
    return SkuSizeTableRecord(
        size_table_id=size_table_id,
        product_id="prod_1",
        version=version,
        status="draft_parsed",
        source_kind="shopify_html",
        fit_notes="runs small",
        measurements_json='{"M": {"chest_cm": 104.0}}',
        ig_media_ids_json="[]",
        approved_by=None,
        approved_at_utc=None,
        created_at_utc="2026-01-01T00:00:00.000Z",
    )


def _inquiry(inquiry_id: str, external_event_id: str) -> IgInquiryRecord:
    return IgInquiryRecord(
        inquiry_id=inquiry_id,
        external_event_id=external_event_id,
        source_kind="comment",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="reply_target",
        coalesced_text="what size should I get?",
        status="debouncing",
        status_reason=None,
        session_epoch=0,
        idempotency_key=None,
        recommended_size=None,
        variant_id=None,
        reply_text=None,
        cart_permalink=None,
        attribution_token="attr_1",
        received_at_utc="2026-01-01T00:00:00.000Z",
        first_received_at_utc="2026-01-01T00:00:00.000Z",
        debounce_until_utc="2026-01-01T00:00:03.000Z",
        dispatched_at_utc=None,
    )


def test_initialize_schema_pragmas_tables_seed_and_idempotent(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        table_names = {str(row["name"]) for row in rows}
        assert len(TABLE_NAMES) == 16
        assert table_names == set(TABLE_NAMES)
        seeded = StoreConfigRepository(conn).get()
        assert seeded.id == 1
        assert seeded.plan_tier == "free_byo_ai"
        assert seeded.monthly_reply_cap == 25
        assert seeded.session_epoch == 0
        assert seeded.updated_at_utc == clock.now_iso()
        clock.advance(60)
        initialize_schema(conn, clock)
        assert StoreConfigRepository(conn).get().updated_at_utc == "2026-01-01T00:00:00.000Z"
        count = conn.execute("SELECT COUNT(*) FROM store_config").fetchone()[0]
        assert count == 1
    finally:
        conn.close()


def test_store_config_update_and_pause_epoch(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    try:
        repo = StoreConfigRepository(conn)
        clock.advance(10)
        updated = repo.update_fields(
            {"shop_domain": "shop.example.com", "monthly_reply_cap": 50}, clock
        )
        assert updated.shop_domain == "shop.example.com"
        assert updated.monthly_reply_cap == 50
        assert updated.updated_at_utc == clock.now_iso()
        with pytest.raises(ValueError):
            repo.update_fields({}, clock)
        with pytest.raises(ValueError):
            repo.update_fields({"not_a_column": "x"}, clock)
        clock.advance(5)
        paused = repo.set_outbound_pause(True, "founder pause", clock)
        assert paused.outbound_paused == 1
        assert paused.pause_reason == "founder pause"
        assert paused.session_epoch == 1
        assert paused.updated_at_utc == clock.now_iso()
        clock.advance(5)
        paused_again = repo.set_outbound_pause(True, "still paused", clock)
        assert paused_again.session_epoch == 2
        clock.advance(5)
        resumed = repo.set_outbound_pause(False, "ignored", clock)
        assert resumed.outbound_paused == 0
        assert resumed.pause_reason is None
        assert resumed.session_epoch == 2
        assert resumed.updated_at_utc == clock.now_iso()
    finally:
        conn.close()


def test_shopify_upserts_listings_and_cascade(tmp_path: Path) -> None:
    conn, _ = _setup(tmp_path)
    try:
        repo = ShopifyRepository(conn)
        repo.upsert_product(_product("prod_1"))
        repo.upsert_product(_product("prod_1", title="Updated Shirt"))
        fetched_product = repo.get_product("prod_1")
        assert fetched_product is not None
        assert fetched_product.title == "Updated Shirt"
        assert repo.get_product("missing") is None

        variant = ShopifyVariantRecord(
            variant_id="var_1",
            numeric_variant_id="123",
            product_id="prod_1",
            sku="SHIRT-M",
            size_label="M",
            price_cents=4500,
            unit_cost_cents=2100,
            available_qty=5,
            synced_at_utc="2026-01-01T00:00:00.000Z",
        )
        repo.upsert_variant(variant)
        repo.upsert_variant(variant.model_copy(update={"available_qty": 2}))
        fetched_variant = repo.get_variant("var_1")
        assert fetched_variant is not None
        assert fetched_variant.available_qty == 2
        assert len(repo.list_variants_for_product("prod_1")) == 1

        repo.upsert_order(_order("ord_1"))
        repo.upsert_order(_order("ord_1").model_copy(update={"total_cents": 9000}))
        fetched_order = repo.get_order("ord_1")
        assert fetched_order is not None
        assert fetched_order.total_cents == 9000

        item = ShopifyOrderItemRecord(
            line_item_id="li_1",
            order_id="ord_1",
            product_id="prod_1",
            variant_id="var_1",
            size_label="M",
            quantity=1,
            unit_price_cents=4500,
        )
        repo.upsert_order_item(item)
        repo.upsert_order_item(item.model_copy(update={"quantity": 2}))
        items = repo.list_order_items("ord_1")
        assert len(items) == 1
        assert items[0].quantity == 2

        fulfillment = ShopifyFulfillmentRecord(
            fulfillment_id="ful_1",
            order_id="ord_1",
            carrier="USPS",
            shipment_status="in_transit",
            in_transit_at_utc="2026-01-03T00:00:00.000Z",
            last_scan_at_utc=None,
            delivered_at_utc=None,
            created_at_utc="2026-01-03T00:00:00.000Z",
        )
        repo.upsert_fulfillment(fulfillment)
        repo.upsert_fulfillment(
            fulfillment.model_copy(update={"delivered_at_utc": "2026-01-05T00:00:00.000Z"})
        )
        fulfillments = repo.list_fulfillments("ord_1")
        assert len(fulfillments) == 1
        assert fulfillments[0].delivered_at_utc == "2026-01-05T00:00:00.000Z"

        refund = ShopifyRefundRecord(
            refund_id="ref_1",
            order_id="ord_1",
            line_item_id="li_1",
            quantity=1,
            refund_amount_cents=4500,
            reason_code="size",
            created_at_utc="2026-01-04T00:00:00.000Z",
        )
        repo.upsert_refund(refund)
        repo.upsert_refund(refund.model_copy(update={"quantity": 0}))
        refunds = repo.list_refunds("ord_1")
        assert len(refunds) == 1
        assert refunds[0].quantity == 0

        conn.execute("DELETE FROM shopify_products WHERE product_id = 'prod_1'")
        assert repo.get_variant("var_1") is None
        assert repo.list_variants_for_product("prod_1") == []
        conn.execute("DELETE FROM shopify_orders WHERE order_id = 'ord_1'")
        assert repo.list_order_items("ord_1") == []
        assert repo.list_fulfillments("ord_1") == []
        assert repo.list_refunds("ord_1") == []
    finally:
        conn.close()


def test_size_tables_inquiries_and_attribution(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    try:
        ShopifyRepository(conn).upsert_product(_product("prod_1"))
        ShopifyRepository(conn).upsert_order(_order("ord_1"))
        repo = SizingInquiryRepository(conn)
        repo.create_size_table(_size_table("st_1", 1))
        first = repo.approve_size_table(
            "st_1", "founder@example.com", clock, fit_notes_override="true to size"
        )
        assert first.status == "approved"
        assert first.fit_notes == "true to size"
        assert first.approved_by == "founder@example.com"
        assert first.approved_at_utc == clock.now_iso()
        assert first.ig_media_ids_json == "[]"

        repo.create_size_table(_size_table("st_2", 2))
        clock.advance(10)
        second = repo.approve_size_table(
            "st_2", "founder@example.com", clock, ig_media_ids=["media_1", "media_2"]
        )
        assert second.status == "approved"
        assert second.ig_media_ids_json == '["media_1", "media_2"]'
        archived = repo.get_size_table("st_1")
        assert archived is not None
        assert archived.status == "archived"
        approved = repo.get_approved_size_table_for_product("prod_1")
        assert approved is not None
        assert approved.size_table_id == "st_2"
        versions = repo.list_size_tables_for_product("prod_1")
        assert [table.size_table_id for table in versions] == ["st_2", "st_1"]
        with pytest.raises(SizeTableNotFoundError):
            repo.approve_size_table("missing", "founder@example.com", clock)

        inquiry = _inquiry("inq_1", "evt_ext_1")
        assert repo.create_inquiry(inquiry) == inquiry
        assert repo.get_inquiry("inq_1") == inquiry
        assert repo.get_inquiry_by_external_event_id("evt_ext_1") == inquiry
        assert repo.get_inquiry_by_attribution_token("attr_1") == inquiry
        assert repo.get_inquiry("missing") is None

        replied = repo.update_inquiry_status("inq_1", "replied", "sent", clock, dispatched_at=True)
        assert replied.status == "replied"
        assert replied.dispatched_at_utc == clock.now_iso()
        with pytest.raises(InquiryNotFoundError):
            repo.update_inquiry_status("missing", "replied", None, clock)

        clock.advance(1)
        claimed = repo.compare_and_set_inquiry_status(
            "inq_1", "replied", "dispatching", "cas", clock
        )
        assert claimed.status == "dispatching"
        assert claimed.status_reason == "cas"
        with pytest.raises(InquiryStateConflictError):
            repo.compare_and_set_inquiry_status("inq_1", "replied", "dispatching", "stale", clock)

        attribution = AttributionRecord(
            attribution_token="attr_1",
            inquiry_id="inq_1",
            order_id="ord_1",
            gross_cents=4500,
            clawback_cents=0,
            net_cents=4500,
            attributed_at_utc="2026-01-02T00:00:00.000Z",
            updated_at_utc="2026-01-02T00:00:00.000Z",
        )
        repo.upsert_attribution(attribution)
        updated = repo.upsert_attribution(
            attribution.model_copy(
                update={
                    "clawback_cents": 500,
                    "net_cents": 4000,
                    "updated_at_utc": "2026-01-03T00:00:00.000Z",
                }
            )
        )
        assert updated.clawback_cents == 500
        fetched = repo.get_attribution("attr_1")
        assert fetched is not None
        assert fetched.net_cents == 4000
        assert repo.get_attribution("missing") is None
    finally:
        conn.close()


def test_outbox_enqueue_dedupe_and_claim_window(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    try:
        repo = EventsOutboxRepository(conn)
        job = repo.enqueue_outbox_job(
            "debounce_flush", {"b": 1, "a": 2}, clock, dedupe_key="dedupe_1"
        )
        assert job.job_id.startswith("job_")
        assert job.status == "pending"
        assert job.attempts == 0
        assert job.max_attempts == 4
        assert job.payload_json == '{"a": 2, "b": 1}'
        assert job.created_at_utc == clock.now_iso()
        duplicate = repo.enqueue_outbox_job(
            "debounce_flush", {"a": 99}, clock, dedupe_key="dedupe_1"
        )
        assert duplicate.job_id == job.job_id
        assert duplicate.payload_json == job.payload_json
        with pytest.raises(ValueError):
            repo.enqueue_outbox_job("deadman_check", {}, clock, max_attempts=0)

        future = repo.enqueue_outbox_job(
            "meta_fetch_verify",
            {"inquiry_id": "inq_1"},
            clock,
            run_after_utc="2026-01-01T00:00:30.000Z",
        )
        assert repo.count_active_outbox_jobs() == 2
        claimed_first = repo.claim_due_outbox_job(clock)
        assert claimed_first is not None
        assert claimed_first.job_id == job.job_id
        assert claimed_first.status == "running"
        assert claimed_first.attempts == 1
        assert repo.claim_due_outbox_job(clock) is None
        clock.advance(30)
        claimed_future = repo.claim_due_outbox_job(clock)
        assert claimed_future is not None
        assert claimed_future.job_id == future.job_id
        assert repo.claim_due_outbox_job(clock, kinds=[]) is None
    finally:
        conn.close()


def test_outbox_kind_filter_complete_and_fail_paths(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    try:
        repo = EventsOutboxRepository(conn)
        other = repo.enqueue_outbox_job("deadman_check", {"n": 1}, clock)
        matching = repo.enqueue_outbox_job(
            "stripe_fetch_verify",
            {"event_id": "evt_1"},
            clock,
            run_after_utc="2026-01-01T00:00:10.000Z",
        )
        clock.advance(10)
        claimed = repo.claim_due_outbox_job(
            clock, kinds=["meta_fetch_verify", "stripe_fetch_verify"]
        )
        assert claimed is not None
        assert claimed.job_id == matching.job_id
        completed = repo.complete_outbox_job(matching.job_id)
        assert completed is not None
        assert completed.status == "completed"
        assert repo.complete_outbox_job(matching.job_id) is None
        assert repo.get_outbox_job(other.job_id) is not None
        assert repo.get_outbox_job("missing") is None

        retrying = repo.enqueue_outbox_job("stripe_fetch_verify", {}, clock, max_attempts=2)
        first_claim = repo.claim_due_outbox_job(clock)
        assert first_claim is not None
        assert first_claim.job_id == other.job_id
        retry_claim = repo.claim_due_outbox_job(clock)
        assert retry_claim is not None
        assert retry_claim.job_id == retrying.job_id
        failed_once = repo.fail_outbox_job(
            retrying.job_id, "timeout", clock, retry_delay_seconds=30
        )
        assert failed_once is not None
        assert failed_once.status == "pending"
        assert failed_once.attempts == 1
        assert failed_once.last_error == "timeout"
        assert failed_once.run_after_utc == "2026-01-01T00:00:40.000Z"
        assert repo.claim_due_outbox_job(clock) is None
        clock.advance(30)
        second_claim = repo.claim_due_outbox_job(clock)
        assert second_claim is not None
        assert second_claim.attempts == 2
        dead = repo.fail_outbox_job(retrying.job_id, "still timeout", clock)
        assert dead is not None
        assert dead.status == "dead_letter"
        assert dead.last_error == "still timeout"
        assert repo.count_active_outbox_jobs() == 1
        assert repo.fail_outbox_job("missing", "x", clock) is None
        assert repo.fail_outbox_job(retrying.job_id, "x", clock) is None
    finally:
        conn.close()


def test_claim_due_outbox_job_is_exclusive_across_connections(tmp_path: Path) -> None:
    db_path = tmp_path / "tovara.sqlite"
    setup_conn = open_sqlite(db_path)
    clock = ManualClock()
    try:
        initialize_schema(setup_conn, clock)
        job = EventsOutboxRepository(setup_conn).enqueue_outbox_job(
            "deadman_check", {"x": 1}, clock
        )
    finally:
        setup_conn.close()

    conn_a = open_sqlite(db_path)
    conn_b = open_sqlite(db_path)
    barrier = threading.Barrier(2)

    def attempt(conn: sqlite3.Connection) -> OutboxJobRecord | None:
        repo = EventsOutboxRepository(conn)
        barrier.wait(timeout=5)
        return repo.claim_due_outbox_job(clock)

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(attempt, conn_a), pool.submit(attempt, conn_b)]
            results = [future.result(timeout=10) for future in futures]
        claimed = [record for record in results if record is not None]
        assert len(claimed) == 1
        assert claimed[0].job_id == job.job_id
        assert results.count(None) == 1
        stored = EventsOutboxRepository(conn_a).get_outbox_job(job.job_id)
        assert stored is not None
        assert stored.status == "running"
        assert stored.attempts == 1
        assert EventsOutboxRepository(conn_a).claim_due_outbox_job(clock) is None
    finally:
        conn_a.close()
        conn_b.close()
