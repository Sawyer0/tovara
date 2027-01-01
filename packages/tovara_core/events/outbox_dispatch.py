"""Dispatch one claimed outbox job through its core ports and adapters."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any

from tovara_core.clock import Clock
from tovara_core.events.klaviyo_sync import run_klaviyo_sync
from tovara_core.events.outbox_actions import (
    run_deadman_check,
    run_debounce_flush,
    run_deliver_mcp_webhook,
    run_meta_fetch_verify,
    run_shopify_fetch_verify,
    run_stripe_fetch_verify,
    run_turnkey_dispatch,
    run_weekly_xray,
)
from tovara_core.events.outbox_store import decode_job_payload
from tovara_core.events.sep3415_service import Sep3415EventService
from tovara_core.events.turnkey_port import TurnkeyEventConsumer
from tovara_core.gateway import (
    MetaGatewayAdapter,
    ResendGatewayAdapter,
    ShopifyGatewayAdapter,
    SlackGatewayAdapter,
    StripeGatewayAdapter,
)
from tovara_core.gateway.klaviyo_adapter import KlaviyoGatewayAdapter
from tovara_core.settings import TovaraSettings
from tovara_core.storage import OutboxJobRecord


async def dispatch_outbox_job(
    *,
    job: OutboxJobRecord,
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    event_service: Sep3415EventService,
    resolver: Callable[..., list[Any]] | None,
    facade: Any | None,
    shopify_adapter: ShopifyGatewayAdapter,
    meta_adapter: MetaGatewayAdapter,
    stripe_adapter: StripeGatewayAdapter,
    slack_adapter: SlackGatewayAdapter,
    resend_adapter: ResendGatewayAdapter,
    klaviyo_adapter: KlaviyoGatewayAdapter,
    turnkey_consumer: TurnkeyEventConsumer | None,
) -> None:
    """Dispatch every durable job kind and reject unknown kinds loudly."""
    payload = decode_job_payload(job)
    if job.kind == "debounce_flush":
        await run_debounce_flush(conn=conn, settings=settings, clock=clock, payload=payload)
    elif job.kind == "deadman_check":
        await run_deadman_check(conn=conn, settings=settings, clock=clock, payload=payload)
    elif job.kind == "deliver_mcp_webhook":
        await run_deliver_mcp_webhook(
            conn=conn,
            settings=settings,
            clock=clock,
            payload=payload,
            http_client=event_service.http_client,
            event_service=event_service,
            resolver=resolver,
            slack_adapter=slack_adapter,
            resend_adapter=resend_adapter,
        )
    elif job.kind == "shopify_fetch_verify":
        await run_shopify_fetch_verify(
            conn=conn,
            settings=settings,
            clock=clock,
            payload=payload,
            adapter=shopify_adapter,
            event_service=event_service,
        )
    elif job.kind == "meta_fetch_verify":
        await run_meta_fetch_verify(
            conn=conn, settings=settings, clock=clock, payload=payload, adapter=meta_adapter
        )
    elif job.kind == "stripe_fetch_verify":
        await run_stripe_fetch_verify(
            conn=conn, clock=clock, payload=payload, adapter=stripe_adapter
        )
    elif job.kind == "weekly_xray":
        await run_weekly_xray(
            conn=conn,
            settings=settings,
            clock=clock,
            payload=payload,
            facade=facade,
            event_service=event_service,
        )
    elif job.kind == "turnkey_dispatch":
        await run_turnkey_dispatch(payload=payload, consumer=turnkey_consumer)
    elif job.kind == "klaviyo_sync":
        await run_klaviyo_sync(
            conn=conn,
            settings=settings,
            clock=clock,
            payload=payload,
            adapter=klaviyo_adapter,
        )
    else:
        raise ValueError(f"unsupported outbox job kind: {job.kind!r}")
