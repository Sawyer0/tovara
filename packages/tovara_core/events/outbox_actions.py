"""Async execution of each durable outbox job kind."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable, Mapping
from typing import Any, cast

import httpx

from tovara_core.clock import Clock
from tovara_core.dispatch.coalescer import flush_debouncing_inquiry
from tovara_core.events.deadman_failover import (
    run_deadman_check as execute_deadman_check,
)
from tovara_core.events.deadman_failover import schedule_deadman_if_eligible
from tovara_core.events.failover_notify import deliver_founder_upgrade_alert
from tovara_core.events.meta_fetch_apply import apply_meta_hint
from tovara_core.events.sep3415_service import Sep3415EventService
from tovara_core.events.shopify_graphql import (
    ORDER_FETCH_QUERY,
    PRODUCT_FETCH_QUERY,
    extract_order_object,
    extract_product_objects,
)
from tovara_core.events.shopify_order_apply import apply_shopify_order
from tovara_core.events.shopify_product_apply import apply_shopify_products
from tovara_core.events.stripe_fetch_apply import apply_stripe_checkout_session
from tovara_core.events.turnkey_port import TurnkeyEventConsumer
from tovara_core.events.webhook_delivery import deliver_subscription_event
from tovara_core.events.xray_scheduled import evaluate_weekly_xray
from tovara_core.gateway import (
    MetaGatewayAdapter,
    ResendGatewayAdapter,
    ShopifyGatewayAdapter,
    SlackGatewayAdapter,
    StripeGatewayAdapter,
)
from tovara_core.settings import TovaraSettings
from tovara_core.settings_connectors import has_connector_binding


def _optional_str(payload: Mapping[str, Any], key: str) -> str | None:
    value = payload.get(key)
    if isinstance(value, str) and value:
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None


def _require_str(payload: Mapping[str, Any], key: str) -> str:
    value = _optional_str(payload, key)
    if value is None:
        raise ValueError(f"outbox job payload requires {key!r}")
    return value


async def run_debounce_flush(
    *,
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    payload: Mapping[str, Any],
) -> None:
    """Flush a debouncing DM inquiry and schedule its dead-man timer."""
    inquiry_id = _require_str(payload, "inquiry_id")
    record = await asyncio.to_thread(flush_debouncing_inquiry, conn, inquiry_id, clock)
    if record.status == "awaiting_agent":
        await asyncio.to_thread(schedule_deadman_if_eligible, conn, settings, clock, inquiry_id)


async def run_deadman_check(
    *,
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    payload: Mapping[str, Any],
) -> None:
    """Run one atomic dead-man failover check."""
    inquiry_id = _require_str(payload, "inquiry_id")
    await asyncio.to_thread(execute_deadman_check, conn, settings, clock, inquiry_id)


async def run_deliver_mcp_webhook(
    *,
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    payload: Mapping[str, Any],
    http_client: httpx.AsyncClient,
    event_service: Sep3415EventService,
    resolver: Callable[..., list[Any]] | None,
    slack_adapter: SlackGatewayAdapter | None = None,
    resend_adapter: ResendGatewayAdapter | None = None,
) -> None:
    """Deliver a signed subscription event or log a policy escalation event."""
    subscription_id = _optional_str(payload, "subscription_id")
    if subscription_id is not None:
        await deliver_subscription_event(
            conn=conn,
            settings=settings,
            clock=clock,
            http_client=http_client,
            payload=payload,
            resolver=resolver,
        )
        return
    if _optional_str(payload, "alert_kind") == "founder_upgrade":
        await deliver_founder_upgrade_alert(
            conn,
            settings,
            clock,
            payload,
            slack_adapter=slack_adapter,
            resend_adapter=resend_adapter,
        )
        return
    event_name = _optional_str(payload, "event_name")
    if event_name is None:
        return
    event_payload = {key: value for key, value in payload.items() if key != "event_name"}
    await asyncio.to_thread(event_service.emit_event, event_name, event_payload)


async def run_turnkey_dispatch(
    *, payload: Mapping[str, Any], consumer: TurnkeyEventConsumer | None
) -> None:
    """Dispatch one durable event to the optional paid Turnkey consumer."""
    event_name = _require_str(payload, "event_name")
    raw_payload = payload.get("event_payload")
    if not isinstance(raw_payload, Mapping):
        raise ValueError("turnkey_dispatch payload requires an event_payload mapping")
    if consumer is None:
        raise RuntimeError("turnkey_dispatch requires a configured TurnkeyEventConsumer")
    result = await consumer.handle_event(event_name, cast(Mapping[str, Any], raw_payload))
    if result.get("handled") is False and result.get("reason") in {
        "decider_failed",
        "store_config_unavailable",
        "notification_failed",
    }:
        raise RuntimeError(f"turnkey_dispatch failed: {result.get('reason')}")


async def run_shopify_fetch_verify(
    *,
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    payload: Mapping[str, Any],
    adapter: ShopifyGatewayAdapter,
    event_service: Sep3415EventService,
) -> None:
    """Fetch canonical Shopify order/product state outward and persist it."""
    order_id = _optional_str(payload, "order_id")
    if order_id is not None:
        response = await adapter.query_graphql(ORDER_FETCH_QUERY, variables={"id": order_id})
        order_obj = extract_order_object(response)
        if order_obj is None:
            raise RuntimeError("Shopify fetch-back returned no order")
        await asyncio.to_thread(apply_shopify_order, conn, settings, clock, payload, order_obj)
        return
    product_id = _optional_str(payload, "product_id")
    if product_id is None:
        return
    response = await adapter.query_graphql(PRODUCT_FETCH_QUERY, variables={"id": product_id})
    products = extract_product_objects(response, product_id)
    if not products:
        raise RuntimeError("Shopify fetch-back returned no product")
    event_payloads = await asyncio.to_thread(apply_shopify_products, conn, clock, payload, products)
    for event_payload in event_payloads:
        await asyncio.to_thread(event_service.emit_event, "drop.product_detected", event_payload)


async def run_meta_fetch_verify(
    *,
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    payload: Mapping[str, Any],
    adapter: MetaGatewayAdapter,
) -> None:
    """Fetch canonical Meta comment/DM state outward and ingest idempotently."""
    comment_id = _optional_str(payload, "comment_id")
    message_id = _optional_str(payload, "message_id") or _optional_str(payload, "mid")
    if comment_id is not None:
        canonical = await adapter.fetch_comment(comment_id)
    elif message_id is not None:
        canonical = await adapter.fetch_message(message_id)
    else:
        return
    record = await asyncio.to_thread(apply_meta_hint, conn, settings, clock, payload, canonical)
    if record is not None and record.status == "awaiting_agent":
        await asyncio.to_thread(
            schedule_deadman_if_eligible, conn, settings, clock, record.inquiry_id
        )


async def run_stripe_fetch_verify(
    *,
    conn: sqlite3.Connection,
    clock: Clock,
    payload: Mapping[str, Any],
    adapter: StripeGatewayAdapter,
) -> None:
    """Fetch authoritative Stripe checkout status and update plan/audit state."""
    session_id = _require_str(payload, "checkout_session_id")
    session = await adapter.fetch_checkout_session(session_id)
    await asyncio.to_thread(apply_stripe_checkout_session, conn, clock, session_id, session)


async def run_weekly_xray(
    *,
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    payload: Mapping[str, Any],
    facade: Any | None,
    event_service: Sep3415EventService,
) -> None:
    """Run scheduled weekly X-Rays through the facade or core checks."""
    del payload
    if facade is not None:
        await facade.sync_shopify_store(lookback_days=90)
        await facade.run_margin_xray(refresh_sync=False, emit_alert=True)
        return
    alerts = await asyncio.to_thread(evaluate_weekly_xray, conn, settings, clock)
    if has_connector_binding(settings, "klaviyo"):
        event_service.notify_outbox()
    for alert_payload in alerts:
        await asyncio.to_thread(event_service.emit_event, "xray.alert_triggered", alert_payload)
