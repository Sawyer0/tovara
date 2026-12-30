"""Signed SEP-3415 webhook delivery with per-delivery SSRF re-validation."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from tovara_core.clock import Clock
from tovara_core.events import ssrf_guard
from tovara_core.events.event_catalog import build_event_envelope
from tovara_core.events.webhook_signer import sign_standard_webhook
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    EventsOutboxRepository,
    McpEventRecord,
    McpEventSubscriptionRecord,
    immediate_transaction,
)


def _load_delivery(
    conn: sqlite3.Connection,
    subscription_id: str,
    event_seq: int,
    event_name: str | None,
    now_iso: str,
) -> tuple[McpEventSubscriptionRecord, McpEventRecord] | None:
    if event_seq < 1:
        return None
    repo = EventsOutboxRepository(conn)
    subscription = repo.get_event_subscription(subscription_id)
    if subscription is None or subscription.active != 1:
        return None
    if subscription.expires_at_utc <= now_iso:
        return None
    if event_seq <= subscription.last_delivered_seq:
        return None
    resolved_name = event_name if event_name is not None else subscription.event_name
    if resolved_name != subscription.event_name:
        return None
    records = repo.poll_mcp_events(resolved_name, event_seq - 1, 1)
    if len(records) != 1 or records[0].seq != event_seq:
        return None
    return subscription, records[0]


def _advance_cursor(conn: sqlite3.Connection, subscription_id: str, event_seq: int) -> None:
    repo = EventsOutboxRepository(conn)
    with immediate_transaction(conn):
        repo.advance_subscription_cursor(subscription_id, event_seq)


async def deliver_subscription_event(
    *,
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    http_client: httpx.AsyncClient,
    payload: Mapping[str, Any],
    resolver: Callable[..., list[Any]] | None,
) -> None:
    """Deliver one logged event to an active subscription with HMAC headers."""
    subscription_id = payload.get("subscription_id")
    if not isinstance(subscription_id, str) or not subscription_id:
        return
    event_seq = payload.get("event_seq")
    if isinstance(event_seq, bool) or not isinstance(event_seq, int):
        raise ValueError("deliver_mcp_webhook payload requires integer event_seq")
    event_name_raw = payload.get("event_name")
    event_name = event_name_raw if isinstance(event_name_raw, str) else None
    loaded = await asyncio.to_thread(
        _load_delivery,
        conn,
        subscription_id,
        event_seq,
        event_name,
        clock.now_iso(),
    )
    if loaded is None:
        return
    subscription, record = loaded
    validated_ips = await asyncio.to_thread(
        ssrf_guard.validate_callback_url,
        subscription.callback_url,
        app_env=settings.app_env,
        resolver=resolver,
    )
    pinned_url, host_header, extensions = ssrf_guard.pin_request_url(
        subscription.callback_url, validated_ips
    )
    body_bytes = json.dumps(
        build_event_envelope(record),
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    timestamp = int(clock.now_utc().timestamp())
    headers = sign_standard_webhook(
        secret=subscription.client_secret,
        message_id=record.event_id,
        timestamp=timestamp,
        payload=body_bytes,
    )
    headers["content-type"] = "application/json"
    headers["host"] = host_header
    try:
        response = await http_client.post(
            pinned_url,
            content=body_bytes,
            headers=headers,
            timeout=5.0,
            follow_redirects=False,
            extensions=extensions,
        )
    except httpx.HTTPError as error:
        raise RuntimeError(f"webhook delivery request failed: {type(error).__name__}") from error
    if not 200 <= response.status_code < 300:
        raise RuntimeError(f"webhook delivery returned status {response.status_code}")
    await asyncio.to_thread(_advance_cursor, conn, subscription.subscription_id, record.seq)
