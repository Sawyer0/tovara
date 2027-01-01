"""Additional focused SQLite table definitions."""

from __future__ import annotations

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
    "return_reasons",
)

RETURN_REASONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS return_reasons (
    return_reason_id TEXT PRIMARY KEY,
    source_provider TEXT NOT NULL CHECK (source_provider IN ('loop_returns', 'redo')),
    external_return_id TEXT NOT NULL, order_id TEXT, order_name TEXT, product_id TEXT,
    variant_id TEXT, line_item_id TEXT, sku TEXT, raw_reason TEXT NOT NULL,
    fit_category TEXT NOT NULL CHECK (fit_category IN (
        'too_small', 'too_large', 'poor_fit', 'bracketing', 'quality_defect', 'style_other'
    )),
    outcome TEXT NOT NULL CHECK (outcome IN ('refund', 'exchange', 'store_credit', 'unknown')),
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
    created_at_utc TEXT NOT NULL, synced_at_utc TEXT NOT NULL
)
"""
