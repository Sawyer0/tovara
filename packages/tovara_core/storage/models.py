"""Pydantic records mirroring the canonical SQLite schema columns."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

OutboxJobKind = Literal[
    "deadman_check",
    "debounce_flush",
    "deliver_mcp_webhook",
    "shopify_fetch_verify",
    "meta_fetch_verify",
    "stripe_fetch_verify",
    "turnkey_dispatch",
    "weekly_xray",
    "klaviyo_sync",
]
InquiryStatus = Literal[
    "debouncing",
    "filtered_noise",
    "awaiting_agent",
    "dispatching",
    "replied",
    "escalated",
    "unanswered_failover",
    "blocked_preflight",
    "uncertain_escalated",
]


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class StoreConfigRecord(_Record):
    id: Literal[1]
    shop_domain: str | None
    ig_user_id: str | None
    plan_tier: Literal["free_byo_ai", "paid_high_volume", "paid_turnkey"]
    monthly_reply_cap: int
    replies_used_this_period: int
    billing_period_start_utc: str | None
    outbound_paused: Literal[0, 1]
    pause_reason: str | None
    two_way_ship_cost_cents: int
    promised_ship_days: int
    founder_email: str | None
    slack_channel_id: str | None
    webhook_ingress_token_hash: str | None
    mcp_bearer_token_hash: str | None
    admin_session_secret_hash: str | None
    bootstrap_claimed: Literal[0, 1] = 0
    connector_ids_json: str
    session_epoch: int
    last_failover_alert_utc: str | None
    updated_at_utc: str


class ShopifyProductRecord(_Record):
    product_id: str
    title: str
    handle: str | None
    body_html: str | None
    product_type: str | None
    status: str | None
    metafields_json: str
    published_at_utc: str | None
    synced_at_utc: str


class ShopifyVariantRecord(_Record):
    variant_id: str
    numeric_variant_id: str
    product_id: str
    sku: str | None
    size_label: str | None
    price_cents: int
    unit_cost_cents: int | None
    available_qty: int
    synced_at_utc: str


class ShopifyOrderRecord(_Record):
    order_id: str
    order_name: str | None
    customer_hash: str | None
    customer_external_id: str | None = None
    financial_status: str | None
    fulfillment_status: str | None
    total_cents: int
    cart_agent_ref: str | None
    cancelled_at_utc: str | None
    created_at_utc: str
    synced_at_utc: str


class ShopifyOrderItemRecord(_Record):
    line_item_id: str
    order_id: str
    product_id: str | None
    variant_id: str | None
    size_label: str | None
    quantity: int
    unit_price_cents: int


class ShopifyFulfillmentRecord(_Record):
    fulfillment_id: str
    order_id: str
    carrier: str | None
    shipment_status: str | None
    in_transit_at_utc: str | None
    last_scan_at_utc: str | None
    delivered_at_utc: str | None
    created_at_utc: str


class ShopifyRefundRecord(_Record):
    refund_id: str
    order_id: str
    line_item_id: str | None
    quantity: int
    refund_amount_cents: int
    reason_code: str | None
    created_at_utc: str


class ReturnReasonRecord(_Record):
    return_reason_id: str
    source_provider: Literal["loop_returns", "redo"]
    external_return_id: str
    order_id: str | None
    order_name: str | None
    product_id: str | None
    variant_id: str | None
    line_item_id: str | None
    sku: str | None
    raw_reason: str
    fit_category: Literal[
        "too_small", "too_large", "poor_fit", "bracketing", "quality_defect", "style_other"
    ]
    outcome: Literal["refund", "exchange", "store_credit", "unknown"]
    quantity: int
    created_at_utc: str
    synced_at_utc: str


class SkuSizeTableRecord(_Record):
    size_table_id: str
    product_id: str
    version: int
    status: Literal["draft_parsed", "approved", "archived"]
    source_kind: Literal["shopify_html", "shopify_metafield", "manual_text"]
    fit_notes: str | None
    measurements_json: str
    ig_media_ids_json: str
    approved_by: str | None
    approved_at_utc: str | None
    created_at_utc: str


class IgInquiryRecord(_Record):
    inquiry_id: str
    external_event_id: str
    source_kind: Literal["comment", "dm"]
    ig_media_id: str | None
    product_id: str | None
    sender_igsid_hash: str | None
    sender_reply_target_id: str | None
    coalesced_text: str | None
    status: InquiryStatus
    status_reason: str | None
    session_epoch: int
    idempotency_key: str | None
    recommended_size: str | None
    variant_id: str | None
    reply_text: str | None
    cart_permalink: str | None
    attribution_token: str | None
    received_at_utc: str
    first_received_at_utc: str
    debounce_until_utc: str | None
    dispatched_at_utc: str | None


class AttributionRecord(_Record):
    attribution_token: str
    inquiry_id: str
    order_id: str
    gross_cents: int
    clawback_cents: int
    net_cents: int
    attributed_at_utc: str
    updated_at_utc: str


class XrayRunRecord(_Record):
    run_id: str
    trigger_kind: Literal["manual", "scheduled_cron"]
    window_days: int
    window_clamped_60d: Literal[0, 1]
    findings_json: str
    created_at_utc: str


class McpEventSubscriptionRecord(_Record):
    subscription_id: str
    event_name: str
    filter_arguments_json: str
    callback_url: str
    client_secret: str
    expires_at_utc: str
    active: Literal[0, 1]
    last_delivered_seq: int
    created_at_utc: str


class McpEventRecord(_Record):
    seq: int
    event_id: str
    event_name: str
    payload_json: str
    created_at_utc: str


class AuditLogRecord(_Record):
    audit_id: str
    actor: str
    action: str
    target_id: str | None
    outcome: str
    metadata_json: str
    created_at_utc: str


class OutboxJobRecord(_Record):
    job_id: str
    kind: OutboxJobKind
    dedupe_key: str | None
    payload_json: str
    status: Literal["pending", "running", "completed", "dead_letter"]
    attempts: int
    max_attempts: int
    run_after_utc: str
    last_error: str | None
    created_at_utc: str
