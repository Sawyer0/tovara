"""Canonical 16-table SQLite DDL and schema initialization."""

from __future__ import annotations

import json
import sqlite3

from tovara_core.clock import Clock
from tovara_core.settings import TovaraSettings
from tovara_core.storage.connection import immediate_transaction
from tovara_core.storage.schema_migration import migrate_store_config_schema

TABLE_NAMES: tuple[str, ...] = (
    "store_config",
    "shopify_products",
    "shopify_variants",
    "shopify_orders",
    "shopify_order_items",
    "shopify_fulfillments",
    "shopify_refunds",
    "sku_size_tables",
    "ig_inquiries",
    "attributions",
    "xray_runs",
    "mcp_event_subscriptions",
    "mcp_events_log",
    "outbox_jobs",
    "action_tokens",
    "audit_log",
)

_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS store_config (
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
        promised_ship_days INTEGER NOT NULL DEFAULT 5 CHECK (promised_ship_days >= 0),
        founder_email TEXT, slack_channel_id TEXT, webhook_ingress_token_hash TEXT,
        mcp_bearer_token_hash TEXT, admin_session_secret_hash TEXT,
        bootstrap_claimed INTEGER NOT NULL DEFAULT 0 CHECK (bootstrap_claimed IN (0, 1)),
        connector_ids_json TEXT NOT NULL DEFAULT '{}',
        session_epoch INTEGER NOT NULL DEFAULT 0 CHECK (session_epoch >= 0),
        last_failover_alert_utc TEXT, updated_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shopify_products (
        product_id TEXT PRIMARY KEY, title TEXT NOT NULL, handle TEXT, body_html TEXT,
        product_type TEXT, status TEXT, metafields_json TEXT NOT NULL DEFAULT '{}',
        published_at_utc TEXT, synced_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shopify_variants (
        variant_id TEXT PRIMARY KEY, numeric_variant_id TEXT NOT NULL,
        product_id TEXT NOT NULL REFERENCES shopify_products(product_id) ON DELETE CASCADE,
        sku TEXT, size_label TEXT,
        price_cents INTEGER NOT NULL DEFAULT 0 CHECK (price_cents >= 0),
        unit_cost_cents INTEGER CHECK (unit_cost_cents IS NULL OR unit_cost_cents >= 0),
        available_qty INTEGER NOT NULL DEFAULT 0, synced_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shopify_orders (
        order_id TEXT PRIMARY KEY, order_name TEXT, customer_hash TEXT,
        financial_status TEXT, fulfillment_status TEXT, cart_agent_ref TEXT,
        total_cents INTEGER NOT NULL DEFAULT 0, created_at_utc TEXT NOT NULL,
        cancelled_at_utc TEXT, synced_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shopify_order_items (
        line_item_id TEXT PRIMARY KEY, order_id TEXT NOT NULL
            REFERENCES shopify_orders(order_id) ON DELETE CASCADE,
        product_id TEXT, variant_id TEXT, size_label TEXT,
        quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
        unit_price_cents INTEGER NOT NULL DEFAULT 0 CHECK (unit_price_cents >= 0)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shopify_fulfillments (
        fulfillment_id TEXT PRIMARY KEY, order_id TEXT NOT NULL
            REFERENCES shopify_orders(order_id) ON DELETE CASCADE,
        carrier TEXT, shipment_status TEXT, in_transit_at_utc TEXT, last_scan_at_utc TEXT,
        delivered_at_utc TEXT, created_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shopify_refunds (
        refund_id TEXT PRIMARY KEY,
        order_id TEXT NOT NULL REFERENCES shopify_orders(order_id) ON DELETE CASCADE,
        line_item_id TEXT,
        quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
        refund_amount_cents INTEGER NOT NULL DEFAULT 0 CHECK (refund_amount_cents >= 0),
        reason_code TEXT, created_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sku_size_tables (
        size_table_id TEXT PRIMARY KEY,
        product_id TEXT NOT NULL REFERENCES shopify_products(product_id) ON DELETE CASCADE,
        version INTEGER NOT NULL CHECK (version >= 1),
        status TEXT NOT NULL DEFAULT 'draft_parsed'
            CHECK (status IN ('draft_parsed', 'approved', 'archived')),
        source_kind TEXT NOT NULL
            CHECK (source_kind IN ('shopify_html', 'shopify_metafield', 'manual_text')),
        fit_notes TEXT, measurements_json TEXT NOT NULL,
        ig_media_ids_json TEXT NOT NULL DEFAULT '[]',
        approved_by TEXT, approved_at_utc TEXT, created_at_utc TEXT NOT NULL,
        UNIQUE (product_id, version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ig_inquiries (
        inquiry_id TEXT PRIMARY KEY, external_event_id TEXT NOT NULL UNIQUE,
        source_kind TEXT NOT NULL CHECK (source_kind IN ('comment', 'dm')),
        ig_media_id TEXT, product_id TEXT, sender_igsid_hash TEXT,
        sender_reply_target_id TEXT, coalesced_text TEXT,
        status TEXT NOT NULL DEFAULT 'debouncing' CHECK (status IN (
            'debouncing', 'filtered_noise', 'awaiting_agent', 'dispatching',
            'replied', 'escalated', 'unanswered_failover', 'blocked_preflight',
            'uncertain_escalated'
        )),
        status_reason TEXT,
        session_epoch INTEGER NOT NULL DEFAULT 0 CHECK (session_epoch >= 0),
        idempotency_key TEXT UNIQUE, recommended_size TEXT, variant_id TEXT,
        reply_text TEXT, cart_permalink TEXT, attribution_token TEXT UNIQUE,
        received_at_utc TEXT NOT NULL, first_received_at_utc TEXT NOT NULL,
        debounce_until_utc TEXT, dispatched_at_utc TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS attributions (
        attribution_token TEXT PRIMARY KEY,
        inquiry_id TEXT NOT NULL REFERENCES ig_inquiries(inquiry_id),
        order_id TEXT NOT NULL UNIQUE REFERENCES shopify_orders(order_id),
        gross_cents INTEGER NOT NULL CHECK (gross_cents >= 0),
        clawback_cents INTEGER NOT NULL DEFAULT 0 CHECK (clawback_cents >= 0),
        net_cents INTEGER NOT NULL CHECK (net_cents >= 0),
        attributed_at_utc TEXT NOT NULL, updated_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS xray_runs (
        run_id TEXT PRIMARY KEY,
        trigger_kind TEXT NOT NULL CHECK (trigger_kind IN ('manual', 'scheduled_cron')),
        window_days INTEGER NOT NULL CHECK (window_days >= 1),
        window_clamped_60d INTEGER NOT NULL DEFAULT 0 CHECK (window_clamped_60d IN (0, 1)),
        findings_json TEXT NOT NULL, created_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mcp_event_subscriptions (
        subscription_id TEXT PRIMARY KEY, event_name TEXT NOT NULL,
        filter_arguments_json TEXT NOT NULL DEFAULT '{}',
        callback_url TEXT NOT NULL, client_secret TEXT NOT NULL, expires_at_utc TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
        last_delivered_seq INTEGER NOT NULL DEFAULT 0 CHECK (last_delivered_seq >= 0),
        created_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mcp_events_log (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE,
        event_name TEXT NOT NULL, payload_json TEXT NOT NULL, created_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS outbox_jobs (
        job_id TEXT PRIMARY KEY, kind TEXT NOT NULL, dedupe_key TEXT,
        payload_json TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'running', 'completed', 'dead_letter')),
        attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        max_attempts INTEGER NOT NULL DEFAULT 4 CHECK (max_attempts >= 1),
        run_after_utc TEXT NOT NULL, last_error TEXT, created_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS action_tokens (
        token_hash TEXT PRIMARY KEY,
        action_type TEXT NOT NULL
            CHECK (action_type IN ('approve_size_table', 'pause_outbound', 'upgrade_turnkey')),
        target_id TEXT NOT NULL, expires_at_utc TEXT NOT NULL,
        consumed_at_utc TEXT, created_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_log (
        audit_id TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
        target_id TEXT, outcome TEXT NOT NULL,
        metadata_json TEXT NOT NULL DEFAULT '{}', created_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_outbox_jobs_active_dedupe ON outbox_jobs (dedupe_key)
        WHERE dedupe_key IS NOT NULL AND status IN ('pending', 'running')
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_outbox_jobs_due
        ON outbox_jobs (status, run_after_utc, created_at_utc)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_ig_inquiries_status ON ig_inquiries (status, received_at_utc)
    """,
)


def initialize_schema(
    conn: sqlite3.Connection,
    clock: Clock,
    *,
    settings: TovaraSettings | None = None,
) -> None:
    """Create all 16 application tables and seed the singleton store_config row."""
    resolved = settings if settings is not None else TovaraSettings()
    with immediate_transaction(conn):
        for statement in _SCHEMA_STATEMENTS:
            conn.execute(statement)
        migrate_store_config_schema(conn)
        conn.execute(
            """
            INSERT OR IGNORE INTO store_config (
                id, plan_tier, monthly_reply_cap, replies_used_this_period, outbound_paused,
                two_way_ship_cost_cents, promised_ship_days, connector_ids_json,
                session_epoch, updated_at_utc
            ) VALUES (1, 'free_byo_ai', ?, 0, 0, ?, ?, ?, 0, ?)
            """,
            (
                resolved.monthly_reply_cap_default,
                resolved.two_way_ship_cost_cents_default,
                resolved.promised_ship_days_default,
                json.dumps(resolved.connector_ids, sort_keys=True),
                clock.now_iso(),
            ),
        )
