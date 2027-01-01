"""Repository and schema tests for tovara_core.storage."""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from tests.clock import ManualClock
from tovara_core.actions import ActionTokenService, UnsupportedActionTypeError
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    TABLE_NAMES,
    AttributionRecord,
    EventsOutboxRepository,
    IgInquiryRecord,
    InquiryNotFoundError,
    InquiryStateConflictError,
    OutboxJobRecord,
    ReturnReasonRecord,
    ReturnReasonRepository,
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
    StoreConfigRecord,
    StoreConfigRepository,
    immediate_transaction,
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
        assert len(TABLE_NAMES) == 17
        assert table_names == set(TABLE_NAMES)
        order_columns = {
            str(row["name"]) for row in conn.execute("PRAGMA table_info(shopify_orders)")
        }
        assert "customer_external_id" in order_columns
        seeded = StoreConfigRepository(conn).get()
        assert seeded.id == 1
        assert seeded.plan_tier == "free_byo_ai"
        assert seeded.monthly_reply_cap == 25
        assert seeded.session_epoch == 0
        assert seeded.bootstrap_claimed == 0
        assert seeded.updated_at_utc == clock.now_iso()
        clock.advance(60)
        initialize_schema(conn, clock)
        assert StoreConfigRepository(conn).get().updated_at_utc == "2026-01-01T00:00:00.000Z"
        count = conn.execute("SELECT COUNT(*) FROM store_config").fetchone()[0]
        assert count == 1
    finally:
        conn.close()


def test_shopify_customer_external_id_migration_is_idempotent(tmp_path: Path) -> None:
    conn = open_sqlite(tmp_path / "legacy_orders.sqlite")
    clock = ManualClock()
    conn.execute(
        """
        CREATE TABLE shopify_orders (
            order_id TEXT PRIMARY KEY, order_name TEXT, customer_hash TEXT,
            financial_status TEXT, fulfillment_status TEXT, cart_agent_ref TEXT,
            total_cents INTEGER NOT NULL DEFAULT 0, created_at_utc TEXT NOT NULL,
            cancelled_at_utc TEXT, synced_at_utc TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        INSERT INTO shopify_orders (
            order_id, order_name, customer_hash, financial_status, fulfillment_status,
            cart_agent_ref, total_cents, created_at_utc, cancelled_at_utc, synced_at_utc
        ) VALUES ('ord-legacy', '#1000', 'hash-1', 'paid', 'fulfilled', NULL, 5000,
            '2026-01-01T00:00:00.000Z', NULL, '2026-01-01T00:00:00.000Z')
        """
    )
    conn.commit()
    try:
        initialize_schema(conn, clock)
        initialize_schema(conn, clock)
        columns = [str(row[1]) for row in conn.execute("PRAGMA table_info(shopify_orders)")]
        assert columns.count("customer_external_id") == 1
        preserved = ShopifyRepository(conn).get_order("ord-legacy")
        assert preserved is not None
        assert preserved.order_name == "#1000"
        assert preserved.customer_external_id is None
        tables = {
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert "return_reasons" in tables
    finally:
        conn.close()


def test_return_reason_repository_upserts_and_filters(tmp_path: Path) -> None:
    conn, _clock = _setup(tmp_path)
    record = ReturnReasonRecord(
        return_reason_id="loop_returns:r1:item1",
        source_provider="loop_returns",
        external_return_id="r1",
        order_id="order-1",
        order_name="#1001",
        product_id="product-1",
        variant_id="variant-1",
        line_item_id="line-1",
        sku="HOODIE-M",
        raw_reason="Size too small",
        fit_category="too_small",
        outcome="exchange",
        quantity=1,
        created_at_utc="2026-01-01T00:00:00.000Z",
        synced_at_utc="2026-01-01T00:00:00.000Z",
    )
    try:
        repo = ReturnReasonRepository(conn)
        repo.upsert_return_reason(record)
        updated = record.model_copy(update={"synced_at_utc": "2026-01-02T00:00:00.000Z"})
        repo.upsert_return_reason(updated)
        assert repo.list_return_reasons(product_id="product-1") == [updated]
        assert repo.list_return_reasons(order_id="missing") == []
    finally:
        conn.close()


def test_claim_bootstrap_admin_claims_once_and_rejects_replay(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    try:
        repo = StoreConfigRepository(conn)
        assert repo.get().bootstrap_claimed == 0
        first_hash = secrets.token_hex(32)
        claimed_at = clock.now_iso()
        claimed = repo.claim_bootstrap_admin(first_hash, clock)
        assert claimed is not None
        assert claimed.bootstrap_claimed == 1
        assert claimed.admin_session_secret_hash == first_hash
        assert claimed.updated_at_utc == claimed_at
        audits = EventsOutboxRepository(conn).list_audit_logs()
        assert len(audits) == 1
        assert audits[0].actor == "bootstrap"
        assert audits[0].action == "claim_bootstrap_admin"
        assert audits[0].outcome == "claimed"
        assert audits[0].target_id == "store_config"

        clock.advance(30)
        second_hash = secrets.token_hex(32)
        assert repo.claim_bootstrap_admin(second_hash, clock) is None
        stored = repo.get()
        assert stored.admin_session_secret_hash == first_hash
        assert stored.updated_at_utc == claimed_at
        assert len(EventsOutboxRepository(conn).list_audit_logs()) == 1
    finally:
        conn.close()


def test_claim_bootstrap_admin_is_exclusive_across_connections(tmp_path: Path) -> None:
    db_path = tmp_path / "tovara.sqlite"
    setup_conn = open_sqlite(db_path)
    clock = ManualClock()
    try:
        initialize_schema(setup_conn, clock)
    finally:
        setup_conn.close()

    conn_a = open_sqlite(db_path)
    conn_b = open_sqlite(db_path)
    barrier = threading.Barrier(2)
    hash_a = secrets.token_hex(32)
    hash_b = secrets.token_hex(32)

    def attempt(conn: sqlite3.Connection, secret_hash: str) -> StoreConfigRecord | None:
        barrier.wait(timeout=5)
        return StoreConfigRepository(conn).claim_bootstrap_admin(secret_hash, clock)

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(attempt, conn_a, hash_a),
                pool.submit(attempt, conn_b, hash_b),
            ]
            results = [future.result(timeout=10) for future in futures]
        claimed = [record for record in results if record is not None]
        assert len(claimed) == 1
        assert results.count(None) == 1
        stored = StoreConfigRepository(conn_a).get()
        assert stored.bootstrap_claimed == 1
        assert stored.admin_session_secret_hash in {hash_a, hash_b}
        assert claimed[0].admin_session_secret_hash == stored.admin_session_secret_hash
        assert len(EventsOutboxRepository(conn_a).list_audit_logs()) == 1
    finally:
        conn_a.close()
        conn_b.close()


def _create_legacy_store_config_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE store_config (
            id INTEGER PRIMARY KEY CHECK (id = 1), shop_domain TEXT, ig_user_id TEXT,
            plan_tier TEXT NOT NULL DEFAULT 'free_byo_ai'
                CHECK (plan_tier IN ('free_byo_ai', 'paid_high_volume', 'paid_turnkey')),
            monthly_reply_cap INTEGER NOT NULL DEFAULT 25 CHECK (monthly_reply_cap >= 0),
            replies_used_this_period INTEGER NOT NULL DEFAULT 0
                CHECK (replies_used_this_period >= 0),
            billing_period_start_utc TEXT,
            outbound_paused INTEGER NOT NULL DEFAULT 0 CHECK (outbound_paused IN (0, 1)),
            pause_reason TEXT,
            two_way_ship_cost_cents INTEGER NOT NULL DEFAULT 1200
                CHECK (two_way_ship_cost_cents >= 0),
            promised_ship_days INTEGER NOT NULL DEFAULT 5
                CHECK (promised_ship_days >= 0),
            founder_email TEXT, slack_channel_id TEXT,
            webhook_ingress_token_hash TEXT, mcp_bearer_token_hash TEXT,
            admin_session_secret_hash TEXT,
            connector_ids_json TEXT NOT NULL DEFAULT '{}',
            session_epoch INTEGER NOT NULL DEFAULT 0 CHECK (session_epoch >= 0),
            last_failover_alert_utc TEXT, updated_at_utc TEXT NOT NULL
        )
        """
    )


def test_initialize_schema_migrates_legacy_claimed_store_config_to_claimed(
    tmp_path: Path,
) -> None:
    conn = open_sqlite(tmp_path / "legacy_claimed.sqlite")
    clock = ManualClock()
    legacy_hash = secrets.token_hex(32)
    try:
        _create_legacy_store_config_table(conn)
        conn.execute(
            """
            INSERT INTO store_config (id, admin_session_secret_hash, updated_at_utc)
            VALUES (1, ?, ?)
            """,
            (legacy_hash, clock.now_iso()),
        )
        columns_before = {
            str(row[1]) for row in conn.execute("PRAGMA table_info(store_config)").fetchall()
        }
        assert "bootstrap_claimed" not in columns_before

        initialize_schema(conn, clock)
        initialize_schema(conn, clock)

        columns_after = {
            str(row[1]) for row in conn.execute("PRAGMA table_info(store_config)").fetchall()
        }
        assert "bootstrap_claimed" in columns_after
        migrated = StoreConfigRepository(conn).get()
        assert migrated.bootstrap_claimed == 1
        assert migrated.admin_session_secret_hash == legacy_hash
        assert StoreConfigRepository(conn).claim_bootstrap_admin(secrets.token_hex(32), clock) is (
            None
        )
        assert StoreConfigRepository(conn).get().admin_session_secret_hash == legacy_hash
    finally:
        conn.close()


def test_initialize_schema_migrates_legacy_unclaimed_store_config_and_claims_once(
    tmp_path: Path,
) -> None:
    conn = open_sqlite(tmp_path / "legacy_unclaimed.sqlite")
    clock = ManualClock()
    try:
        _create_legacy_store_config_table(conn)
        conn.execute(
            "INSERT INTO store_config (id, admin_session_secret_hash, updated_at_utc) "
            "VALUES (1, NULL, ?)",
            (clock.now_iso(),),
        )
        initialize_schema(conn, clock)
        migrated = StoreConfigRepository(conn).get()
        assert migrated.bootstrap_claimed == 0
        assert migrated.admin_session_secret_hash is None
        new_hash = secrets.token_hex(32)
        claimed = StoreConfigRepository(conn).claim_bootstrap_admin(new_hash, clock)
        assert claimed is not None
        assert claimed.bootstrap_claimed == 1
        assert claimed.admin_session_secret_hash == new_hash
        assert StoreConfigRepository(conn).claim_bootstrap_admin(secrets.token_hex(32), clock) is (
            None
        )
    finally:
        conn.close()


def test_action_service_fails_closed_on_unknown_action_type(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    try:
        raw_token = f"act_{secrets.token_hex(16)}"
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        conn.execute("PRAGMA ignore_check_constraints = ON")
        try:
            conn.execute(
                """
                INSERT INTO action_tokens (
                    token_hash, action_type, target_id, expires_at_utc,
                    consumed_at_utc, created_at_utc
                ) VALUES (?, 'delete_store', 'store_config', ?, NULL, ?)
                """,
                (token_hash, "2026-01-02T00:00:00.000Z", clock.now_iso()),
            )
        finally:
            conn.execute("PRAGMA ignore_check_constraints = OFF")
        service = ActionTokenService(conn, clock)
        with pytest.raises(UnsupportedActionTypeError):
            service.preview_token(raw_token)
        with pytest.raises(UnsupportedActionTypeError):
            service.redeem_token(raw_token, "founder@shop.test")
        row = conn.execute(
            "SELECT consumed_at_utc FROM action_tokens WHERE token_hash = ?", (token_hash,)
        ).fetchone()
        assert row["consumed_at_utc"] is None
        assert EventsOutboxRepository(conn).list_audit_logs() == []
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
        claimed = repo.compare_and_set_inquiry_status("inq_1", "replied", "dispatching", "cas")
        assert claimed.status == "dispatching"
        assert claimed.status_reason == "cas"
        with pytest.raises(InquiryStateConflictError):
            repo.compare_and_set_inquiry_status("inq_1", "replied", "dispatching", "stale")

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


def test_initialize_schema_uses_settings_defaults(tmp_path: Path) -> None:
    conn = open_sqlite(tmp_path / "tovara.sqlite")
    clock = ManualClock()
    settings = TovaraSettings(
        monthly_reply_cap_default=42,
        two_way_ship_cost_cents_default=1500,
        promised_ship_days_default=7,
        connector_ids={"shopify": "conn_shopify"},
    )
    try:
        initialize_schema(conn, clock, settings=settings)
        seeded = StoreConfigRepository(conn).get()
        assert seeded.monthly_reply_cap == 42
        assert seeded.two_way_ship_cost_cents == 1500
        assert seeded.promised_ship_days == 7
        assert seeded.connector_ids_json == '{"shopify": "conn_shopify"}'
    finally:
        conn.close()


def test_nested_immediate_transaction_rolls_back_inner_savepoint(tmp_path: Path) -> None:
    conn, _clock = _setup(tmp_path)
    try:
        repo = ShopifyRepository(conn)
        with immediate_transaction(conn):
            repo.upsert_product(_product("prod_outer"))
            with pytest.raises(RuntimeError), immediate_transaction(conn):
                repo.upsert_product(_product("prod_inner"))
                raise RuntimeError("inner failure")
            assert repo.get_product("prod_outer") is not None
            assert repo.get_product("prod_inner") is None
        assert repo.get_product("prod_outer") is not None
        assert repo.get_product("prod_inner") is None
    finally:
        conn.close()


def test_dedupe_key_reusable_after_job_completes_or_dead_letters(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    try:
        repo = EventsOutboxRepository(conn)
        first = repo.enqueue_outbox_job("debounce_flush", {"v": 1}, clock, dedupe_key="entity_1")
        duplicate = repo.enqueue_outbox_job(
            "debounce_flush", {"v": 2}, clock, dedupe_key="entity_1"
        )
        assert duplicate.job_id == first.job_id
        claimed = repo.claim_due_outbox_job(clock)
        assert claimed is not None
        repo.complete_outbox_job(first.job_id)
        second = repo.enqueue_outbox_job(
            "debounce_flush", {"v": 3}, clock, dedupe_key="entity_1", max_attempts=2
        )
        assert second.job_id != first.job_id
        assert second.status == "pending"
        assert second.payload_json == '{"v": 3}'

        assert repo.claim_due_outbox_job(clock) is not None
        failed_once = repo.fail_outbox_job(second.job_id, "boom", clock, retry_delay_seconds=0)
        assert failed_once is not None
        assert failed_once.status == "pending"
        assert repo.claim_due_outbox_job(clock) is not None
        dead_letter = repo.fail_outbox_job(second.job_id, "final", clock)
        assert dead_letter is not None
        assert dead_letter.status == "dead_letter"
        third = repo.enqueue_outbox_job("debounce_flush", {"v": 4}, clock, dedupe_key="entity_1")
        assert third.job_id not in {first.job_id, second.job_id}
        assert third.status == "pending"
    finally:
        conn.close()


def test_shopify_list_queries_support_optional_filters(tmp_path: Path) -> None:
    conn, _clock = _setup(tmp_path)
    try:
        repo = ShopifyRepository(conn)
        repo.upsert_product(_product("prod_1"))
        repo.upsert_product(_product("prod_2", title="Second Shirt"))
        assert [item.product_id for item in repo.list_products()] == ["prod_1", "prod_2"]

        variant_one = ShopifyVariantRecord(
            variant_id="var_1",
            numeric_variant_id="101",
            product_id="prod_1",
            sku="SHIRT-M",
            size_label="M",
            price_cents=4500,
            unit_cost_cents=None,
            available_qty=4,
            synced_at_utc="2026-01-01T00:00:00.000Z",
        )
        variant_two = variant_one.model_copy(
            update={"variant_id": "var_2", "numeric_variant_id": "102", "product_id": "prod_2"}
        )
        repo.upsert_variant(variant_one)
        repo.upsert_variant(variant_two)
        assert len(repo.list_variants()) == 2
        assert [item.variant_id for item in repo.list_variants("prod_1")] == ["var_1"]

        repo.upsert_order(_order("ord_1"))
        assert [item.order_id for item in repo.list_orders()] == ["ord_1"]
        item_one = ShopifyOrderItemRecord(
            line_item_id="li_1",
            order_id="ord_1",
            product_id="prod_1",
            variant_id="var_1",
            size_label="M",
            quantity=1,
            unit_price_cents=4500,
        )
        repo.upsert_order_item(item_one)
        assert len(repo.list_order_items()) == 1
        assert len(repo.list_order_items("ord_1")) == 1
        assert repo.list_order_items("ord_missing") == []

        fulfillment = ShopifyFulfillmentRecord(
            fulfillment_id="ful_1",
            order_id="ord_1",
            carrier="USPS",
            shipment_status="in_transit",
            in_transit_at_utc=None,
            last_scan_at_utc=None,
            delivered_at_utc=None,
            created_at_utc="2026-01-03T00:00:00.000Z",
        )
        repo.upsert_fulfillment(fulfillment)
        assert len(repo.list_fulfillments()) == 1
        assert len(repo.list_fulfillments("ord_1")) == 1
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
        assert len(repo.list_refunds()) == 1
        assert len(repo.list_refunds("ord_1")) == 1
    finally:
        conn.close()


def test_sizing_inquiry_debounce_dispatch_and_pacing_queries(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    try:
        ShopifyRepository(conn).upsert_product(_product("prod_1"))
        repo = SizingInquiryRepository(conn)
        repo.create_size_table(_size_table("st_1", 1))
        repo.create_size_table(_size_table("st_2", 2))
        repo.approve_size_table("st_1", "founder@example.com", clock)
        repo.approve_size_table("st_2", "founder@example.com", clock)
        approved = repo.list_approved_size_tables()
        assert [table.size_table_id for table in approved] == ["st_2"]

        dm = _inquiry("inq_dm", "evt_dm_1").model_copy(
            update={
                "source_kind": "dm",
                "sender_igsid_hash": "igsid_hash",
                "attribution_token": None,
            }
        )
        repo.create_inquiry(dm)
        active = repo.get_active_debouncing_dm("igsid_hash")
        assert active is not None
        assert active.inquiry_id == "inq_dm"
        assert repo.get_active_debouncing_dm("other_hash") is None
        updated = repo.update_debouncing_dm(
            "inq_dm",
            "coalesced text",
            "2026-01-01T00:00:05.000Z",
            "2026-01-01T00:00:08.000Z",
            external_event_id="evt_dm_2",
        )
        assert updated is not None
        assert updated.coalesced_text == "coalesced text"
        assert updated.external_event_id == "evt_dm_2"
        repo.update_inquiry_status("inq_dm", "awaiting_agent", None, clock)
        assert repo.update_debouncing_dm("inq_dm", "ignored", "a", "b") is None

        idem = _inquiry("inq_idem", "evt_idem_1").model_copy(
            update={"idempotency_key": "idem_key_1", "attribution_token": None}
        )
        repo.create_inquiry(idem)
        by_idem = repo.get_inquiry_by_idempotency_key("idem_key_1")
        assert by_idem is not None
        assert by_idem.inquiry_id == "inq_idem"
        assert repo.get_inquiry_by_idempotency_key("missing") is None

        claim_source = _inquiry("inq_claim", "evt_claim_1").model_copy(
            update={"status": "awaiting_agent", "session_epoch": 2, "attribution_token": None}
        )
        repo.create_inquiry(claim_source)
        assert (
            repo.claim_inquiry_for_dispatch(
                "inq_claim", 1, "idem_claim", "M", "var_1", "text", "url", "attr_claim"
            )
            is None
        )
        claimed = repo.claim_inquiry_for_dispatch(
            "inq_claim", 2, "idem_claim", "M", "var_1", "reply text", "https://cart", "attr_claim"
        )
        assert claimed is not None
        assert claimed.status == "dispatching"
        assert claimed.idempotency_key == "idem_claim"
        assert claimed.recommended_size == "M"
        assert claimed.variant_id == "var_1"
        assert claimed.reply_text == "reply text"
        assert claimed.cart_permalink == "https://cart"
        assert claimed.attribution_token == "attr_claim"
        assert (
            repo.claim_inquiry_for_dispatch(
                "inq_claim", 2, "idem_other", "L", "var_2", "x", "y", "attr_other"
            )
            is None
        )

        comment_one = _inquiry("inq_c1", "evt_c1").model_copy(update={"attribution_token": None})
        comment_two = _inquiry("inq_c2", "evt_c2").model_copy(update={"attribution_token": None})
        repo.create_inquiry(comment_one)
        repo.create_inquiry(comment_two)
        repo.update_inquiry_status("inq_c1", "replied", "sent", clock, dispatched_at=True)
        clock.advance(60)
        repo.update_inquiry_status(
            "inq_c2", "uncertain_escalated", "timeout", clock, dispatched_at=True
        )
        assert repo.count_dispatched_comments_since("2026-01-01T00:00:00.000Z") == 2
        assert repo.count_dispatched_comments_since("2026-01-01T00:00:30.000Z") == 1
        assert repo.count_dispatched_comments_since("2026-01-02T00:00:00.000Z") == 0
    finally:
        conn.close()


def test_events_subscriptions_xray_and_audit_queries(tmp_path: Path) -> None:
    conn, clock = _setup(tmp_path)
    try:
        repo = EventsOutboxRepository(conn)
        first_event = repo.append_mcp_event(
            "ig.sizing_inquiry_received", {"inquiry_id": "i1"}, clock
        )
        second_event = repo.append_mcp_event(
            "ig.sizing_inquiry_received", {"inquiry_id": "i2"}, clock, event_id="evt_fixed"
        )
        assert first_event.event_id.startswith("evt_")
        assert second_event.event_id == "evt_fixed"
        assert second_event.seq > first_event.seq
        assert repo.get_event_tail_seq() == second_event.seq
        polled = repo.poll_mcp_events("ig.sizing_inquiry_received", 0, 10)
        assert [event.seq for event in polled] == [first_event.seq, second_event.seq]
        assert [
            event.seq for event in repo.poll_mcp_events("ig.sizing_inquiry_received", 1, 10)
        ] == [second_event.seq]
        assert repo.poll_mcp_events("other.event", 0, 10) == []
        with pytest.raises(ValueError):
            repo.poll_mcp_events("ig.sizing_inquiry_received", 0, 0)

        subscription = repo.create_event_subscription(
            "ig.sizing_inquiry_received",
            {"status": "awaiting_agent"},
            "https://client.example/events",
            "client_secret_value",
            "2026-01-02T00:00:00.000Z",
            clock,
        )
        assert subscription.subscription_id.startswith("sub_")
        assert subscription.active == 1
        assert subscription.filter_arguments_json == '{"status": "awaiting_agent"}'
        fetched_sub = repo.get_event_subscription(subscription.subscription_id)
        assert fetched_sub == subscription
        assert repo.get_event_subscription("missing") is None
        active_subs = repo.list_active_event_subscriptions(
            "ig.sizing_inquiry_received", "2026-01-01T00:00:00.000Z"
        )
        assert [sub.subscription_id for sub in active_subs] == [subscription.subscription_id]
        assert (
            repo.list_active_event_subscriptions(
                "ig.sizing_inquiry_received", "2026-01-03T00:00:00.000Z"
            )
            == []
        )
        repo.advance_subscription_cursor(subscription.subscription_id, second_event.seq)
        advanced = repo.get_event_subscription(subscription.subscription_id)
        assert advanced is not None
        assert advanced.last_delivered_seq == second_event.seq
        assert repo.deactivate_event_subscription(subscription.subscription_id) is True
        assert repo.deactivate_event_subscription(subscription.subscription_id) is False
        deactivated = repo.get_event_subscription(subscription.subscription_id)
        assert deactivated is not None
        assert deactivated.active == 0

        run_one = repo.insert_xray_run("manual", 90, True, [{"check_id": "cash"}], clock)
        assert run_one.run_id.startswith("xray_")
        assert run_one.window_clamped_60d == 1
        assert run_one.findings_json == '[{"check_id": "cash"}]'
        clock.advance(10)
        run_two = repo.insert_xray_run("scheduled_cron", 30, False, "[]", clock)
        assert repo.get_latest_xray_run() == run_two
        assert [run.run_id for run in repo.list_xray_runs()] == [run_two.run_id, run_one.run_id]
        assert [run.run_id for run in repo.list_xray_runs(1)] == [run_two.run_id]
        with pytest.raises(ValueError):
            repo.insert_xray_run("manual", 0, False, "[]", clock)
        with pytest.raises(ValueError):
            repo.list_xray_runs(0)

        audit_one = repo.append_audit_log(
            "founder@example.com",
            "approve_size_table",
            "ok",
            clock,
            target_id="st_1",
            metadata={"version": 1},
        )
        assert audit_one.audit_id.startswith("aud_")
        assert audit_one.metadata_json == '{"version": 1}'
        clock.advance(5)
        audit_two = repo.append_audit_log("system", "sync_shopify_store", "ok", clock)
        assert repo.list_audit_logs() == [audit_two, audit_one]
        assert repo.list_audit_logs(1) == [audit_two]
        with pytest.raises(ValueError):
            repo.list_audit_logs(0)
    finally:
        conn.close()
