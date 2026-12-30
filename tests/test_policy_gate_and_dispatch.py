"""End-to-end tests for Stage 1 filtering, DM coalescing, policy gate, and attribution."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

import pytest

from tests.clock import ManualClock
from tovara_core.dispatch import (
    ClaimedReplyPlan,
    PolicyRejectionError,
    finalize_reply_dispatch,
    flush_debouncing_inquiry,
    ingest_or_coalesce_inquiry,
    reconcile_order_attribution,
    validate_and_claim_sizing_reply,
)
from tovara_core.dispatch.noise_filter import classify_stage1_noise
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    AttributionRecord,
    EventsOutboxRepository,
    IgInquiryRecord,
    McpEventRecord,
    OutboxJobRecord,
    ShopifyOrderRecord,
    ShopifyProductRecord,
    ShopifyRefundRecord,
    ShopifyRepository,
    ShopifyVariantRecord,
    SizingInquiryRepository,
    SkuSizeTableRecord,
    StoreConfigRepository,
    initialize_schema,
    open_sqlite,
)


@dataclass
class DispatchEnv:
    conn: sqlite3.Connection
    clock: ManualClock
    settings: TovaraSettings


@pytest.fixture
def env(tmp_path: Path) -> Iterator[DispatchEnv]:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "tovara.sqlite")
    settings = TovaraSettings(data_dir=tmp_path)
    initialize_schema(conn, clock, settings=settings)
    StoreConfigRepository(conn).update_fields({"shop_domain": "shop.example.com"}, clock)
    _seed_catalog(conn, clock)
    try:
        yield DispatchEnv(conn=conn, clock=clock, settings=settings)
    finally:
        conn.close()


def _seed_catalog(conn: sqlite3.Connection, clock: ManualClock) -> None:
    synced = clock.now_iso()
    shopify = ShopifyRepository(conn)
    shopify.upsert_product(
        ShopifyProductRecord(
            product_id="prod_1",
            title="Boxy Hoodie",
            handle="boxy-hoodie",
            body_html="<p>Heavyweight hoodie</p>",
            product_type="hoodies",
            status="active",
            metafields_json="{}",
            published_at_utc=synced,
            synced_at_utc=synced,
        )
    )
    shopify.upsert_variant(
        ShopifyVariantRecord(
            variant_id="var_l",
            numeric_variant_id="12345",
            product_id="prod_1",
            sku="HOOD-L",
            size_label="L",
            price_cents=4500,
            unit_cost_cents=None,
            available_qty=5,
            synced_at_utc=synced,
        )
    )
    SizingInquiryRepository(conn).create_size_table(
        SkuSizeTableRecord(
            size_table_id="st_1",
            product_id="prod_1",
            version=1,
            status="approved",
            source_kind="shopify_html",
            fit_notes="boxy fit",
            measurements_json=json.dumps(
                {
                    "S": {"chest_cm": 55.0},
                    "M": {"chest_cm": 58.0},
                    "L": {"chest_cm": 60.96, "length_cm": 72.39},
                },
                sort_keys=True,
            ),
            ig_media_ids_json="[]",
            approved_by="founder",
            approved_at_utc=synced,
            created_at_utc=synced,
        )
    )


def _new_comment(
    env: DispatchEnv,
    external_event_id: str,
    *,
    product_id: str = "prod_1",
    sender_reply_target_id: str = "c_reply_1",
    ig_media_id: str = "media_1",
    text: str = "what size should I get?",
) -> IgInquiryRecord:
    return ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id=external_event_id,
        source_kind="comment",
        text=text,
        ig_media_id=ig_media_id,
        product_id=product_id,
        sender_reply_target_id=sender_reply_target_id,
    )


def _new_dm_awaiting(
    env: DispatchEnv,
    external_event_id: str,
    *,
    sender_igsid_hash: str = "sender_hash",
    product_id: str = "prod_1",
) -> IgInquiryRecord:
    record = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id=external_event_id,
        source_kind="dm",
        text="what size should I get?",
        ig_media_id="media_1",
        product_id=product_id,
        sender_igsid_hash=sender_igsid_hash,
        sender_reply_target_id="dm_thread",
    )
    env.clock.advance(env.settings.dm_debounce_ms / 1000)
    return flush_debouncing_inquiry(env.conn, record.inquiry_id, env.clock)


def _claim(
    env: DispatchEnv,
    inquiry_id: str,
    *,
    key: str = "key_1",
    recommended_size: str = "L",
    variant_id: str = "var_l",
    cited: Mapping[str, float] | None = None,
    reply_text: str = "Size L fits you best.",
    session_epoch: int | None = None,
) -> ClaimedReplyPlan:
    measurements: Mapping[str, float] = {"chest_cm": 60.96} if cited is None else cited
    return validate_and_claim_sizing_reply(
        env.conn,
        env.settings,
        env.clock,
        inquiry_id=inquiry_id,
        idempotency_key=key,
        recommended_size=recommended_size,
        variant_id=variant_id,
        cited_measurements_cm=measurements,
        reply_text=reply_text,
        session_epoch=session_epoch,
    )


def _reject(
    env: DispatchEnv,
    inquiry_id: str,
    expected_code: str,
    *,
    key: str = "key_1",
    recommended_size: str = "L",
    variant_id: str = "var_l",
    cited: Mapping[str, float] | None = None,
    reply_text: str = "Size L fits you best.",
    session_epoch: int | None = None,
) -> PolicyRejectionError:
    measurements: Mapping[str, float] = {"chest_cm": 60.96} if cited is None else cited
    with pytest.raises(PolicyRejectionError) as caught:
        validate_and_claim_sizing_reply(
            env.conn,
            env.settings,
            env.clock,
            inquiry_id=inquiry_id,
            idempotency_key=key,
            recommended_size=recommended_size,
            variant_id=variant_id,
            cited_measurements_cm=measurements,
            reply_text=reply_text,
            session_epoch=session_epoch,
        )
    assert caught.value.code == expected_code
    return caught.value


def _events(env: DispatchEnv) -> list[McpEventRecord]:
    return EventsOutboxRepository(env.conn).poll_mcp_events("ig.sizing_inquiry_received", 0, 20)


def _outbox_jobs(env: DispatchEnv, kind: str | None = None) -> list[OutboxJobRecord]:
    rows = env.conn.execute(
        "SELECT job_id FROM outbox_jobs ORDER BY created_at_utc, job_id"
    ).fetchall()
    jobs = EventsOutboxRepository(env.conn)
    parsed: list[OutboxJobRecord] = []
    for row in rows:
        job = jobs.get_outbox_job(str(row["job_id"]))
        assert job is not None
        if kind is None or job.kind == kind:
            parsed.append(job)
    return parsed


def _payload(event: McpEventRecord) -> dict[str, object]:
    decoded = json.loads(event.payload_json)
    assert isinstance(decoded, dict)
    return cast(dict[str, object], decoded)


def test_three_dm_fragments_coalesce_into_one_awaiting_inquiry(env: DispatchEnv) -> None:
    first = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_evt_1",
        source_kind="dm",
        text="yo",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    assert first.status == "debouncing"
    assert first.debounce_until_utc == "2026-01-01T00:00:03.000Z"
    assert len(_outbox_jobs(env, "debounce_flush")) == 1
    assert _events(env) == []

    env.clock.advance(1.5)
    second = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_evt_2",
        source_kind="dm",
        text="im 5'11 180",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    assert second.inquiry_id == first.inquiry_id
    assert second.coalesced_text == "yo\nim 5'11 180"
    assert second.received_at_utc == "2026-01-01T00:00:01.500Z"
    assert second.debounce_until_utc == "2026-01-01T00:00:04.500Z"
    assert second.status == "debouncing"

    env.clock.advance(1.3)
    third = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_evt_3",
        source_kind="dm",
        text="boxy hoodie M or L?",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    assert third.inquiry_id == second.inquiry_id
    assert third.coalesced_text == "yo\nim 5'11 180\nboxy hoodie M or L?"
    assert third.debounce_until_utc == "2026-01-01T00:00:05.800Z"
    assert _events(env) == []
    assert len(_outbox_jobs(env, "debounce_flush")) == 3

    env.clock.advance(2.9)
    stored = SizingInquiryRepository(env.conn).get_inquiry(first.inquiry_id)
    assert stored is not None and stored.status == "debouncing"

    env.clock.advance(0.1)
    flushed = flush_debouncing_inquiry(env.conn, first.inquiry_id, env.clock)
    assert flushed.status == "awaiting_agent"
    assert flushed.status_reason is None
    assert flushed.coalesced_text == "yo\nim 5'11 180\nboxy hoodie M or L?"
    events = _events(env)
    assert len(events) == 1
    payload = _payload(events[0])
    assert payload["inquiry_id"] == first.inquiry_id
    assert payload["source_kind"] == "dm"
    assert payload["ig_media_id"] == "media_1"
    assert payload["product_id"] == "prod_1"
    assert payload["coalesced_text"] == "yo\nim 5'11 180\nboxy hoodie M or L?"
    assert payload["sender_reply_target_id"] == "thread_1"
    assert payload["status"] == "awaiting_agent"
    assert payload["session_epoch"] == 0
    assert payload["received_at_utc"] == "2026-01-01T00:00:02.800Z"

    repeated = flush_debouncing_inquiry(env.conn, first.inquiry_id, env.clock)
    assert repeated == flushed
    assert len(_events(env)) == 1
    inquiry_count = env.conn.execute("SELECT COUNT(*) FROM ig_inquiries").fetchone()[0]
    assert inquiry_count == 1
    assert len(_outbox_jobs(env, "debounce_flush")) == 3


def test_dm_coalescing_preserves_event_id_and_dedupes_fragment_redelivery(
    env: DispatchEnv,
) -> None:
    first = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_evt_1",
        source_kind="dm",
        text="yo",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    env.clock.advance(1.5)
    second = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_evt_2",
        source_kind="dm",
        text="im 5'11 180",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    assert second.inquiry_id == first.inquiry_id
    assert second.external_event_id == "dm_evt_1"
    assert second.coalesced_text == "yo\nim 5'11 180"

    replay_first = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_evt_1",
        source_kind="dm",
        text="yo",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    replay_second = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_evt_2",
        source_kind="dm",
        text="im 5'11 180",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    stored = SizingInquiryRepository(env.conn).get_inquiry(first.inquiry_id)
    assert stored is not None
    assert replay_first.inquiry_id == first.inquiry_id
    assert replay_second.inquiry_id == first.inquiry_id
    assert stored.coalesced_text == "yo\nim 5'11 180"
    assert stored.external_event_id == "dm_evt_1"
    assert env.conn.execute("SELECT COUNT(*) FROM ig_inquiries").fetchone()[0] == 1
    assert _events(env) == []
    assert len(_outbox_jobs(env, "debounce_flush")) == 2


def test_flush_debouncing_inquiry_waits_for_extended_window(env: DispatchEnv) -> None:
    first = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_wait_1",
        source_kind="dm",
        text="yo",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    env.clock.advance(1.5)
    extended = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_wait_2",
        source_kind="dm",
        text="what size?",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    assert extended.debounce_until_utc == "2026-01-01T00:00:04.500Z"

    env.clock.advance(1.5)
    early = flush_debouncing_inquiry(env.conn, first.inquiry_id, env.clock)
    assert early.status == "debouncing"
    assert _events(env) == []
    rescheduled = [
        job
        for job in _outbox_jobs(env, "debounce_flush")
        if job.run_after_utc == "2026-01-01T00:00:04.500Z"
        and job.dedupe_key == f"debounce_reschedule:{first.inquiry_id}:2026-01-01T00:00:04.500Z"
    ]
    assert len(rescheduled) == 1

    env.clock.advance(1.5)
    flushed = flush_debouncing_inquiry(env.conn, first.inquiry_id, env.clock)
    assert flushed.status == "awaiting_agent"
    assert len(_events(env)) == 1


def test_dm_debounce_twelve_second_ceiling_splits_inquiry(env: DispatchEnv) -> None:
    first = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_evt_0",
        source_kind="dm",
        text="fragment 0 size",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    ceiling_iso = "2026-01-01T00:00:12.000Z"
    last = first
    for step in range(1, 8):
        env.clock.advance(1.5)
        last = ingest_or_coalesce_inquiry(
            env.conn,
            env.settings,
            env.clock,
            external_event_id=f"dm_evt_{step}",
            source_kind="dm",
            text=f"fragment {step} size",
            ig_media_id="media_1",
            product_id="prod_1",
            sender_igsid_hash="sender_hash",
            sender_reply_target_id="thread_1",
        )
        assert last.inquiry_id == first.inquiry_id
        assert last.status == "debouncing"
        assert last.debounce_until_utc is not None
        assert last.debounce_until_utc <= ceiling_iso
    assert last.debounce_until_utc == ceiling_iso
    assert _events(env) == []

    env.clock.advance(1.5)
    split = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="dm_evt_8",
        source_kind="dm",
        text="fragment 8 size",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_igsid_hash="sender_hash",
        sender_reply_target_id="thread_1",
    )
    assert split.inquiry_id != first.inquiry_id
    assert split.status == "debouncing"
    assert split.first_received_at_utc == "2026-01-01T00:00:12.000Z"
    assert split.debounce_until_utc == "2026-01-01T00:00:15.000Z"
    old = SizingInquiryRepository(env.conn).get_inquiry(first.inquiry_id)
    assert old is not None
    assert old.status == "awaiting_agent"
    assert old.debounce_until_utc == ceiling_iso
    events = _events(env)
    assert len(events) == 1
    assert _payload(events[0])["inquiry_id"] == first.inquiry_id
    assert len(_outbox_jobs(env, "debounce_flush")) == 9


def test_stage1_noise_filtering_duplicate_event_and_normal_comment(env: DispatchEnv) -> None:
    assert classify_stage1_noise("🔥🔥 @sneakerhead99", False)[0] is True
    assert classify_stage1_noise("🔥🔥 @sneakerhead99", False)[1]
    assert classify_stage1_noise("@friend what size should I get?", False) == (False, None)
    assert classify_stage1_noise("im 5'11 180", False) == (False, None)
    assert classify_stage1_noise("🔥🔥", False) == (True, "empty_or_emoji_only")
    assert classify_stage1_noise("   ", False) == (True, "empty_or_emoji_only")
    assert classify_stage1_noise("size?", True) == (True, "brand_self_message")

    noise = _new_comment(
        env,
        "comment_noise",
        sender_reply_target_id="c_noise",
        text="🔥🔥 @sneakerhead99",
    )
    assert noise.status == "filtered_noise"
    assert noise.status_reason == "bare_mention_no_sizing_token"
    assert noise.coalesced_text == "🔥🔥 @sneakerhead99"
    assert noise.debounce_until_utc is None
    assert noise.received_at_utc == noise.first_received_at_utc == env.clock.now_iso()

    brand = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id="comment_brand",
        source_kind="comment",
        text="what size is the hoodie?",
        is_brand_sender=True,
        ig_media_id="media_1",
        product_id="prod_1",
        sender_reply_target_id="c_brand",
    )
    assert brand.status == "filtered_noise"
    assert brand.status_reason == "brand_self_message"
    emoji = _new_comment(env, "comment_emoji", text="🔥🔥")
    assert emoji.status == "filtered_noise"
    assert emoji.status_reason == "empty_or_emoji_only"
    assert _events(env) == []
    assert _outbox_jobs(env) == []

    normal = _new_comment(
        env,
        "comment_ok",
        sender_reply_target_id="c_ok",
        text="@friend what size should I get?",
    )
    assert normal.status == "awaiting_agent"
    assert normal.status_reason is None
    assert normal.debounce_until_utc is None
    assert normal.received_at_utc == normal.first_received_at_utc == env.clock.now_iso()
    events = _events(env)
    assert len(events) == 1
    payload = _payload(events[0])
    assert set(payload) == {
        "inquiry_id",
        "source_kind",
        "ig_media_id",
        "product_id",
        "coalesced_text",
        "sender_reply_target_id",
        "status",
        "session_epoch",
        "received_at_utc",
    }
    assert payload["inquiry_id"] == normal.inquiry_id
    assert payload["source_kind"] == "comment"
    assert payload["ig_media_id"] == "media_1"
    assert payload["product_id"] == "prod_1"
    assert payload["coalesced_text"] == "@friend what size should I get?"
    assert payload["sender_reply_target_id"] == "c_ok"
    assert payload["status"] == "awaiting_agent"
    assert payload["session_epoch"] == 0
    assert payload["received_at_utc"] == env.clock.now_iso()

    duplicate = _new_comment(env, "comment_ok", text="different duplicate body")
    assert duplicate == normal
    assert len(_events(env)) == 1
    inquiry_count = env.conn.execute("SELECT COUNT(*) FROM ig_inquiries").fetchone()[0]
    assert inquiry_count == 4


def test_policy_gate_rejects_ungrounded_and_claims_valid_reply(env: DispatchEnv) -> None:
    inquiry = _new_comment(env, "grounding_1")
    _reject(env, inquiry.inquiry_id, "UNGROUNDED_MEASUREMENT", cited={"chest_cm": 55.0})
    _reject(env, inquiry.inquiry_id, "UNGROUNDED_MEASUREMENT", cited={"inseam_cm": 30.0})
    inquiries = SizingInquiryRepository(env.conn)
    store_repo = StoreConfigRepository(env.conn)
    unchanged = inquiries.get_inquiry(inquiry.inquiry_id)
    assert unchanged is not None
    assert unchanged.status == "awaiting_agent"
    assert unchanged.idempotency_key is None
    assert unchanged.reply_text is None
    assert store_repo.get().replies_used_this_period == 0
    assert _outbox_jobs(env) == []
    assert EventsOutboxRepository(env.conn).list_audit_logs() == []

    plan = _claim(env, inquiry.inquiry_id)
    assert plan.inquiry_id == inquiry.inquiry_id
    assert plan.idempotency_key == "key_1"
    assert plan.recommended_size == "L"
    assert plan.variant_id == "var_l"
    assert plan.reply_text == "Size L fits you best."
    assert plan.source_kind == "comment"
    assert plan.sender_reply_target_id == "c_reply_1"
    assert plan.ig_media_id == "media_1"
    assert plan.session_epoch == 0
    assert plan.idempotent_replay is False
    assert plan.attribution_token.startswith("attr_")
    assert len(plan.attribution_token) == 37
    expected_permalink = (
        "https://shop.example.com/cart/12345:1"
        f"?attributes[_agent_ref]={plan.attribution_token}&utm_source=tovara_ig"
    )
    assert plan.cart_permalink == expected_permalink

    claimed = inquiries.get_inquiry(inquiry.inquiry_id)
    assert claimed is not None
    assert claimed.status == "dispatching"
    assert claimed.idempotency_key == "key_1"
    assert claimed.recommended_size == "L"
    assert claimed.variant_id == "var_l"
    assert claimed.reply_text == "Size L fits you best."
    assert claimed.cart_permalink == plan.cart_permalink
    assert claimed.attribution_token == plan.attribution_token
    assert claimed.dispatched_at_utc is None
    assert store_repo.get().replies_used_this_period == 1

    _reject(env, inquiry.inquiry_id, "INVALID_INQUIRY_STATUS", key="key_2")
    assert store_repo.get().replies_used_this_period == 1
    assert _outbox_jobs(env) == []


def test_empty_citations_allowed_unknown_size_rejected_and_domain_normalized(
    env: DispatchEnv,
) -> None:
    inquiry = _new_comment(env, "grounding_2")
    _reject(env, inquiry.inquiry_id, "UNKNOWN_SIZE", recommended_size="XXL", cited={})
    StoreConfigRepository(env.conn).update_fields(
        {"shop_domain": "https://shop.example.com/"}, env.clock
    )
    plan = _claim(env, inquiry.inquiry_id, cited={})
    assert plan.cart_permalink.startswith(
        "https://shop.example.com/cart/12345:1?attributes[_agent_ref]="
    )
    assert plan.cart_permalink.endswith("&utm_source=tovara_ig")


def test_policy_gate_rejects_store_state_text_epoch_and_promises(env: DispatchEnv) -> None:
    inquiry = _new_comment(env, "gate_states")
    store_repo = StoreConfigRepository(env.conn)
    store_repo.update_fields({"outbound_paused": 1}, env.clock)
    _reject(env, inquiry.inquiry_id, "OUTBOUND_PAUSED")
    store_repo.update_fields(
        {
            "outbound_paused": 0,
            "plan_tier": "free_byo_ai",
            "monthly_reply_cap": 1,
            "replies_used_this_period": 1,
        },
        env.clock,
    )
    _reject(env, inquiry.inquiry_id, "PLAN_CAP_REACHED")
    store_repo.update_fields({"monthly_reply_cap": 25, "replies_used_this_period": 0}, env.clock)
    _reject(env, inquiry.inquiry_id, "REPLY_TOO_LONG", reply_text="x" * 901)
    for text in (
        "Here is a discount for you",
        "Use code SAVE10",
        "Take 10% off today",
        "I can issue a refund",
        "We can cancel that order",
        "money back guarantee",
        "file a chargeback",
    ):
        _reject(env, inquiry.inquiry_id, "PROMO_OR_POLICY_PROMISE", reply_text=text)
    _reject(env, inquiry.inquiry_id, "SESSION_EPOCH_MISMATCH", session_epoch=99)
    store_repo.update_fields({"session_epoch": 1}, env.clock)
    _reject(env, inquiry.inquiry_id, "SESSION_EPOCH_MISMATCH")

    stored = SizingInquiryRepository(env.conn).get_inquiry(inquiry.inquiry_id)
    assert stored is not None and stored.status == "awaiting_agent"
    assert stored.idempotency_key is None
    assert store_repo.get().replies_used_this_period == 0
    assert _outbox_jobs(env) == []
    assert EventsOutboxRepository(env.conn).list_audit_logs() == []


def test_policy_gate_monthly_cap_allows_exactly_one_last_claim(env: DispatchEnv) -> None:
    store_repo = StoreConfigRepository(env.conn)
    store_repo.update_fields({"monthly_reply_cap": 1, "replies_used_this_period": 0}, env.clock)
    first = _new_comment(env, "cap_1")
    second = _new_comment(env, "cap_2")
    plan = _claim(env, first.inquiry_id, key="cap_key_1")
    assert plan.idempotent_replay is False
    assert store_repo.get().replies_used_this_period == 1

    _reject(env, second.inquiry_id, "PLAN_CAP_REACHED", key="cap_key_2")
    stored_second = SizingInquiryRepository(env.conn).get_inquiry(second.inquiry_id)
    assert stored_second is not None and stored_second.status == "awaiting_agent"
    assert store_repo.get().replies_used_this_period == 1
    assert _outbox_jobs(env) == []


def test_policy_gate_monthly_cap_serializes_concurrent_claims(tmp_path: Path) -> None:
    clock = ManualClock()
    settings = TovaraSettings(data_dir=tmp_path)
    conn = open_sqlite(tmp_path / "tovara.sqlite")
    initialize_schema(conn, clock, settings=settings)
    StoreConfigRepository(conn).update_fields(
        {"shop_domain": "shop.example.com", "monthly_reply_cap": 1}, clock
    )
    _seed_catalog(conn, clock)
    env = DispatchEnv(conn=conn, clock=clock, settings=settings)
    first = _new_comment(env, "race_cap_1")
    second = _new_comment(env, "race_cap_2")
    barrier = threading.Barrier(2)
    database_path = tmp_path / "tovara.sqlite"

    def attempt(inquiry_id: str, key: str) -> str:
        worker_conn = open_sqlite(database_path)
        try:
            barrier.wait(timeout=5)
            try:
                validate_and_claim_sizing_reply(
                    worker_conn,
                    settings,
                    clock,
                    inquiry_id=inquiry_id,
                    idempotency_key=key,
                    recommended_size="L",
                    variant_id="var_l",
                    cited_measurements_cm={"chest_cm": 60.96},
                    reply_text="Size L fits you best.",
                )
            except PolicyRejectionError as error:
                return error.code
            return "claimed"
        finally:
            worker_conn.close()

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first_future = pool.submit(attempt, first.inquiry_id, "race_key_1")
            second_future = pool.submit(attempt, second.inquiry_id, "race_key_2")
            outcomes = [first_future.result(timeout=10), second_future.result(timeout=10)]
        assert sorted(outcomes) == ["PLAN_CAP_REACHED", "claimed"]
        assert StoreConfigRepository(conn).get().replies_used_this_period == 1
    finally:
        conn.close()


def test_policy_gate_rejects_expired_comment_and_dm_windows(env: DispatchEnv) -> None:
    comment = _new_comment(env, "window_comment")
    env.clock.advance(7 * 86400)
    _reject(env, comment.inquiry_id, "REPLY_WINDOW_EXPIRED")

    dm = _new_dm_awaiting(env, "window_dm")
    env.clock.advance(86400)
    _reject(env, dm.inquiry_id, "REPLY_WINDOW_EXPIRED")
    inquiries = SizingInquiryRepository(env.conn)
    comment_after = inquiries.get_inquiry(comment.inquiry_id)
    dm_after = inquiries.get_inquiry(dm.inquiry_id)
    assert comment_after is not None and comment_after.status == "awaiting_agent"
    assert dm_after is not None and dm_after.status == "awaiting_agent"
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 0


def test_policy_gate_rejects_out_of_stock_variant(env: DispatchEnv) -> None:
    inquiry = _new_comment(env, "stock_1")
    shopify = ShopifyRepository(env.conn)
    variant = shopify.get_variant("var_l")
    assert variant is not None
    shopify.upsert_variant(variant.model_copy(update={"available_qty": 0}))
    _reject(env, inquiry.inquiry_id, "OUT_OF_STOCK")
    stored = SizingInquiryRepository(env.conn).get_inquiry(inquiry.inquiry_id)
    assert stored is not None and stored.status == "awaiting_agent"
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 0


def test_policy_gate_enforces_comment_hourly_pacing_cap(env: DispatchEnv) -> None:
    env.settings.meta_comment_hourly_cap = 2
    for index in range(2):
        inquiry = _new_comment(env, f"pacing_{index}")
        plan = _claim(env, inquiry.inquiry_id, key=f"pacing_key_{index}")
        finalized = finalize_reply_dispatch(
            env.conn,
            env.settings,
            env.clock,
            inquiry_id=inquiry.inquiry_id,
            idempotency_key=plan.idempotency_key,
            outcome="success",
        )
        assert finalized.status == "replied"
    third = _new_comment(env, "pacing_2")
    _reject(env, third.inquiry_id, "COMMENT_RATE_LIMITED", key="pacing_key_2")
    stored = SizingInquiryRepository(env.conn).get_inquiry(third.inquiry_id)
    assert stored is not None and stored.status == "awaiting_agent"
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 2


def test_policy_gate_idempotent_replay_and_conflict(env: DispatchEnv) -> None:
    inquiry = _new_comment(env, "replay_1")
    plan = _claim(env, inquiry.inquiry_id, key="replay_key")
    replay = _claim(
        env, inquiry.inquiry_id, key="replay_key", recommended_size="M", cited={"chest_cm": 58.0}
    )
    assert replay.idempotent_replay is True
    assert replay.inquiry_id == plan.inquiry_id
    assert replay.recommended_size == "L"
    assert replay.cart_permalink == plan.cart_permalink
    assert replay.attribution_token == plan.attribution_token
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 1

    other = _new_comment(env, "replay_2")
    _reject(env, other.inquiry_id, "IDEMPOTENCY_CONFLICT", key="replay_key")
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 1

    finalized = finalize_reply_dispatch(
        env.conn,
        env.settings,
        env.clock,
        inquiry_id=inquiry.inquiry_id,
        idempotency_key=plan.idempotency_key,
        outcome="success",
    )
    assert finalized.status == "replied"
    replay_after = _claim(env, inquiry.inquiry_id, key="replay_key")
    assert replay_after.idempotent_replay is True
    assert replay_after.attribution_token == plan.attribution_token
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 1
    _reject(env, inquiry.inquiry_id, "INVALID_INQUIRY_STATUS", key="other_key")
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 1


def test_post_connect_5xx_and_timeout_escalate_without_retry(env: DispatchEnv) -> None:
    inquiry = _new_comment(env, "uncertain_1")
    plan = _claim(env, inquiry.inquiry_id, key="uncertain_key_1")
    env.clock.advance(1)
    result = finalize_reply_dispatch(
        env.conn,
        env.settings,
        env.clock,
        inquiry_id=inquiry.inquiry_id,
        idempotency_key=plan.idempotency_key,
        outcome="post_connect_5xx",
        status_code=502,
        error_message="bad gateway",
    )
    assert result.status == "uncertain_escalated"
    assert result.dispatched_at_utc == "2026-01-01T00:00:01.000Z"
    assert result.status_reason is not None
    assert "post_connect_5xx" in result.status_reason
    assert "502" in result.status_reason
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 1

    jobs = _outbox_jobs(env)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.kind == "deliver_mcp_webhook"
    assert job.dedupe_key == f"uncertain_escalation:{inquiry.inquiry_id}"
    assert json.loads(job.payload_json) == {
        "event_name": "ig.sizing_reply_uncertain",
        "inquiry_id": inquiry.inquiry_id,
        "outcome": "post_connect_5xx",
        "status_code": 502,
        "error": "bad gateway",
    }
    audits = EventsOutboxRepository(env.conn).list_audit_logs()
    assert len(audits) == 1
    assert audits[0].actor == "system"
    assert audits[0].action == "escalate_ig_inquiry"
    assert audits[0].target_id == inquiry.inquiry_id
    assert audits[0].outcome == "uncertain_escalated"
    assert json.loads(audits[0].metadata_json) == {
        "outcome": "post_connect_5xx",
        "status_code": 502,
    }

    repeated = finalize_reply_dispatch(
        env.conn,
        env.settings,
        env.clock,
        inquiry_id=inquiry.inquiry_id,
        idempotency_key=plan.idempotency_key,
        outcome="post_connect_5xx",
        status_code=502,
        error_message="bad gateway",
    )
    assert repeated == result
    assert len(_outbox_jobs(env)) == 1
    assert len(EventsOutboxRepository(env.conn).list_audit_logs()) == 1

    env.clock.advance(1)
    second = _new_comment(env, "uncertain_2")
    second_plan = _claim(env, second.inquiry_id, key="uncertain_key_2")
    timeout_result = finalize_reply_dispatch(
        env.conn,
        env.settings,
        env.clock,
        inquiry_id=second.inquiry_id,
        idempotency_key=second_plan.idempotency_key,
        outcome="timeout",
        status_code=None,
        error_message="timed out",
    )
    assert timeout_result.status == "uncertain_escalated"
    assert timeout_result.dispatched_at_utc == env.clock.now_iso()
    assert timeout_result.status_reason == "timeout"
    all_jobs = _outbox_jobs(env)
    assert len(all_jobs) == 2
    assert [job.kind for job in all_jobs] == ["deliver_mcp_webhook", "deliver_mcp_webhook"]
    timeout_job = all_jobs[1]
    assert timeout_job.dedupe_key == f"uncertain_escalation:{second.inquiry_id}"
    assert json.loads(timeout_job.payload_json) == {
        "event_name": "ig.sizing_reply_uncertain",
        "inquiry_id": second.inquiry_id,
        "outcome": "timeout",
        "status_code": None,
        "error": "timed out",
    }
    assert len(EventsOutboxRepository(env.conn).list_audit_logs()) == 2
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 2


def test_client_4xx_escalates_without_quota_rollback_or_retry(env: DispatchEnv) -> None:
    inquiry = _new_comment(env, "client_4xx_1")
    plan = _claim(env, inquiry.inquiry_id, key="client_4xx_key")
    result = finalize_reply_dispatch(
        env.conn,
        env.settings,
        env.clock,
        inquiry_id=inquiry.inquiry_id,
        idempotency_key=plan.idempotency_key,
        outcome="client_4xx",
        status_code=400,
        error_message="bad request",
    )
    assert result.status == "escalated"
    assert result.status_reason == "client_4xx:400"
    assert result.dispatched_at_utc == env.clock.now_iso()
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 1

    jobs = _outbox_jobs(env)
    assert len(jobs) == 1
    assert jobs[0].kind == "deliver_mcp_webhook"
    assert jobs[0].dedupe_key == f"reply_escalation:{inquiry.inquiry_id}"
    assert json.loads(jobs[0].payload_json) == {
        "event_name": "ig.sizing_reply_escalated",
        "inquiry_id": inquiry.inquiry_id,
        "outcome": "client_4xx",
        "status_code": 400,
        "error": "bad request",
    }
    audits = EventsOutboxRepository(env.conn).list_audit_logs()
    assert len(audits) == 1
    assert audits[0].outcome == "escalated"
    assert audits[0].action == "escalate_ig_inquiry"

    repeated = finalize_reply_dispatch(
        env.conn,
        env.settings,
        env.clock,
        inquiry_id=inquiry.inquiry_id,
        idempotency_key=plan.idempotency_key,
        outcome="client_4xx",
        status_code=400,
        error_message="bad request",
    )
    assert repeated == result
    assert len(_outbox_jobs(env)) == 1
    assert len(EventsOutboxRepository(env.conn).list_audit_logs()) == 1


@pytest.mark.parametrize(
    ("outcome", "status_code"),
    [("pre_connect", None), ("rate_limited", 429)],
)
def test_pre_connect_and_rate_limited_rollback_quota(
    env: DispatchEnv,
    outcome: Literal["pre_connect", "rate_limited"],
    status_code: int | None,
) -> None:
    inquiry = _new_comment(env, f"rollback_{outcome}")
    plan = _claim(env, inquiry.inquiry_id, key=f"key_{outcome}")
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 1
    result = finalize_reply_dispatch(
        env.conn,
        env.settings,
        env.clock,
        inquiry_id=inquiry.inquiry_id,
        idempotency_key=plan.idempotency_key,
        outcome=outcome,
        status_code=status_code,
        error_message="connect failed",
    )
    assert result.status == "awaiting_agent"
    assert result.status_reason == f"dispatch_rolled_back:{outcome}"
    assert result.dispatched_at_utc is None
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 0
    assert _outbox_jobs(env) == []
    assert EventsOutboxRepository(env.conn).list_audit_logs() == []

    repeated = finalize_reply_dispatch(
        env.conn,
        env.settings,
        env.clock,
        inquiry_id=inquiry.inquiry_id,
        idempotency_key=plan.idempotency_key,
        outcome=outcome,
        status_code=status_code,
        error_message="connect failed",
    )
    assert repeated == result
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 0

    retry_plan = _claim(env, inquiry.inquiry_id, key=f"retry_{outcome}")
    assert retry_plan.idempotent_replay is False
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 1


def _replied_inquiry_with_token(env: DispatchEnv, external_event_id: str, key: str) -> str:
    inquiry = _new_comment(env, external_event_id)
    plan = _claim(env, inquiry.inquiry_id, key=key)
    finalized = finalize_reply_dispatch(
        env.conn,
        env.settings,
        env.clock,
        inquiry_id=inquiry.inquiry_id,
        idempotency_key=plan.idempotency_key,
        outcome="success",
    )
    assert finalized.status == "replied"
    return plan.attribution_token


def test_order_attribution_gross_to_net_idempotent_refund_clawback(env: DispatchEnv) -> None:
    env.clock.advance(1)
    token = _replied_inquiry_with_token(env, "attr_1", "attr_key_1")
    shopify = ShopifyRepository(env.conn)
    order = ShopifyOrderRecord(
        order_id="ord_1",
        order_name="#1001",
        customer_hash="cust_hash",
        financial_status="paid",
        fulfillment_status="unfulfilled",
        total_cents=12000,
        cart_agent_ref=token,
        cancelled_at_utc=None,
        created_at_utc="2026-01-01T01:00:00.000Z",
        synced_at_utc="2026-01-01T02:00:00.000Z",
    )
    shopify.upsert_order(order)
    refund = ShopifyRefundRecord(
        refund_id="ref_1",
        order_id="ord_1",
        line_item_id=None,
        quantity=1,
        refund_amount_cents=4500,
        reason_code="partial",
        created_at_utc="2026-01-01T03:00:00.000Z",
    )
    shopify.upsert_refund(refund)

    first = reconcile_order_attribution(env.conn, "ord_1", env.settings)
    assert isinstance(first, AttributionRecord)
    assert first.attribution_token == token
    assert first.order_id == "ord_1"
    assert first.gross_cents == 12000
    assert first.clawback_cents == 4500
    assert first.net_cents == 7500
    assert first.attributed_at_utc == "2026-01-01T02:00:00.000Z"
    assert first.updated_at_utc == "2026-01-01T02:00:00.000Z"
    second = reconcile_order_attribution(env.conn, "ord_1", env.settings)
    assert second == first
    assert SizingInquiryRepository(env.conn).get_attribution(token) == first

    shopify.upsert_order(order.model_copy(update={"synced_at_utc": "2026-01-01T04:00:00.000Z"}))
    shopify.upsert_refund(refund)
    resynced = reconcile_order_attribution(env.conn, "ord_1", env.settings)
    assert resynced is not None
    assert resynced.gross_cents == 12000
    assert resynced.clawback_cents == 4500
    assert resynced.net_cents == 7500
    assert resynced.attributed_at_utc == "2026-01-01T02:00:00.000Z"
    assert resynced.updated_at_utc == "2026-01-01T04:00:00.000Z"
    assert reconcile_order_attribution(env.conn, "ord_1", env.settings) == resynced

    shopify.upsert_order(order.model_copy(update={"synced_at_utc": "2026-01-01T05:00:00.000Z"}))
    shopify.upsert_refund(
        ShopifyRefundRecord(
            refund_id="ref_2",
            order_id="ord_1",
            line_item_id=None,
            quantity=2,
            refund_amount_cents=9000,
            reason_code="full",
            created_at_utc="2026-01-01T05:00:00.000Z",
        )
    )
    capped = reconcile_order_attribution(env.conn, "ord_1", env.settings)
    assert capped is not None
    assert capped.gross_cents == 12000
    assert capped.clawback_cents == 12000
    assert capped.net_cents == 0
    assert capped.attributed_at_utc == "2026-01-01T02:00:00.000Z"
    assert capped.updated_at_utc == "2026-01-01T05:00:00.000Z"
    assert reconcile_order_attribution(env.conn, "ord_1", env.settings) == capped


def test_order_attribution_returns_none_outside_window_or_ineligible(env: DispatchEnv) -> None:
    env.clock.advance(1)
    token = _replied_inquiry_with_token(env, "attr_2", "attr_key_2")
    shopify = ShopifyRepository(env.conn)
    assert reconcile_order_attribution(env.conn, "missing_order", env.settings) is None
    shopify.upsert_order(
        ShopifyOrderRecord(
            order_id="ord_none",
            order_name="#1002",
            customer_hash="cust_hash",
            financial_status="paid",
            fulfillment_status="unfulfilled",
            total_cents=12000,
            cart_agent_ref=None,
            cancelled_at_utc=None,
            created_at_utc="2026-01-01T01:00:00.000Z",
            synced_at_utc="2026-01-01T02:00:00.000Z",
        )
    )
    assert reconcile_order_attribution(env.conn, "ord_none", env.settings) is None
    shopify.upsert_order(
        ShopifyOrderRecord(
            order_id="ord_before",
            order_name="#1003",
            customer_hash="cust_hash",
            financial_status="paid",
            fulfillment_status="unfulfilled",
            total_cents=12000,
            cart_agent_ref=token,
            cancelled_at_utc=None,
            created_at_utc="2026-01-01T00:00:00.000Z",
            synced_at_utc="2026-01-01T02:00:00.000Z",
        )
    )
    assert reconcile_order_attribution(env.conn, "ord_before", env.settings) is None
    shopify.upsert_order(
        ShopifyOrderRecord(
            order_id="ord_late",
            order_name="#1004",
            customer_hash="cust_hash",
            financial_status="paid",
            fulfillment_status="unfulfilled",
            total_cents=12000,
            cart_agent_ref=token,
            cancelled_at_utc=None,
            created_at_utc="2026-01-04T00:00:02.000Z",
            synced_at_utc="2026-01-04T01:00:00.000Z",
        )
    )
    assert reconcile_order_attribution(env.conn, "ord_late", env.settings) is None

    unclaimed = _new_comment(env, "attr_3")
    unclaimed_plan = _claim(env, unclaimed.inquiry_id, key="attr_key_3")
    shopify.upsert_order(
        ShopifyOrderRecord(
            order_id="ord_unclaimed",
            order_name="#1005",
            customer_hash="cust_hash",
            financial_status="paid",
            fulfillment_status="unfulfilled",
            total_cents=12000,
            cart_agent_ref=unclaimed_plan.attribution_token,
            cancelled_at_utc=None,
            created_at_utc="2026-01-01T01:00:00.000Z",
            synced_at_utc="2026-01-01T02:00:00.000Z",
        )
    )
    assert reconcile_order_attribution(env.conn, "ord_unclaimed", env.settings) is None
    attribution_count = env.conn.execute("SELECT COUNT(*) FROM attributions").fetchone()[0]
    assert attribution_count == 0
