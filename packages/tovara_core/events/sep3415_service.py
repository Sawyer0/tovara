"""SEP-3415 event discovery, subscription handshake, stateless poll, and emission."""

from __future__ import annotations

import asyncio
import copy
import hmac
import json
import secrets
import sqlite3
import uuid
from collections.abc import Callable, Mapping
from datetime import timedelta
from typing import Any, cast

import httpx

from tovara_core.clock import Clock, format_utc
from tovara_core.events import ssrf_guard
from tovara_core.events.event_catalog import EVENT_DEFINITIONS, EVENT_NAMES, build_event_envelope
from tovara_core.events.sep3415_store import (
    create_subscription,
    deactivate_subscription,
    emit_event_sync,
    enqueue_pending_subscription_deliveries,
    parse_event_cursor,
    poll_event_records,
    tail_event_seq,
)
from tovara_core.events.webhook_signer import sign_standard_webhook
from tovara_core.settings import TovaraSettings
from tovara_core.storage import McpEventRecord

_DEFAULT_TTL_MS = 3_600_000
_MAX_POLL_LIMIT = 200


class WebhookVerificationError(RuntimeError):
    """Raised when the subscriber fails the signed verification handshake."""


def list_event_definitions() -> list[dict[str, Any]]:
    """Return fresh copies of all four SEP-3415 event definitions."""
    return [copy.deepcopy(item) for item in EVENT_DEFINITIONS]


class Sep3415EventService:
    """Serve SEP-3415 events and manage signed webhook subscriptions."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        settings: TovaraSettings,
        clock: Clock,
        *,
        http_client: httpx.AsyncClient | None = None,
        http_transport: httpx.AsyncBaseTransport | None = None,
        resolver: Callable[..., list[Any]] | None = None,
        on_event_emitted: Callable[[], None] | None = None,
    ) -> None:
        self._conn = conn
        self._settings = settings
        self._clock = clock
        self._resolver = resolver
        self._on_event_emitted = on_event_emitted
        self._owns_http_client = http_client is None
        self._http_client = (
            http_client
            if http_client is not None
            else httpx.AsyncClient(
                transport=http_transport,
                follow_redirects=False,
                timeout=5.0,
            )
        )

    @property
    def http_client(self) -> httpx.AsyncClient:
        """Return the async HTTP client used for handshake and deliveries."""
        return self._http_client

    async def aclose(self) -> None:
        """Close the internally owned HTTP client, leaving injected clients open."""
        if self._owns_http_client:
            await self._http_client.aclose()

    def list_event_definitions(self) -> list[dict[str, Any]]:
        """Return the four advertised SEP-3415 event definitions."""
        return list_event_definitions()

    async def subscribe_webhook(
        self,
        *,
        name: str,
        delivery_url: str,
        delivery_secret: str,
        arguments: Mapping[str, Any] | None = None,
        cursor: str | None = None,
        ttl_ms: int | None = None,
    ) -> dict[str, Any]:
        """Validate SSRF policy, complete signed verification, and persist subscription."""
        if name not in EVENT_NAMES:
            raise ValueError(f"unknown event name: {name!r}")
        resolved_ttl = _DEFAULT_TTL_MS if ttl_ms is None else ttl_ms
        if resolved_ttl <= 0:
            raise ValueError("ttl_ms must be positive")
        requested_seq = parse_event_cursor(cursor) if cursor is not None else None
        validated_ips = await asyncio.to_thread(
            ssrf_guard.validate_callback_url,
            delivery_url,
            app_env=self._settings.app_env,
            resolver=self._resolver,
        )
        pinned_url, host_header, extensions = ssrf_guard.pin_request_url(
            delivery_url, validated_ips
        )
        nonce = secrets.token_urlsafe(24)
        message_id = f"ver_{uuid.uuid4().hex}"
        timestamp = int(self._clock.now_utc().timestamp())
        body_bytes = json.dumps(
            {"type": "verification", "challenge": nonce},
            separators=(",", ":"),
        ).encode("utf-8")
        headers = sign_standard_webhook(
            secret=delivery_secret,
            message_id=message_id,
            timestamp=timestamp,
            payload=body_bytes,
        )
        headers["content-type"] = "application/json"
        headers["host"] = host_header
        try:
            response = await self._http_client.post(
                pinned_url,
                content=body_bytes,
                headers=headers,
                timeout=5.0,
                follow_redirects=False,
                extensions=extensions,
            )
        except httpx.HTTPError as error:
            raise WebhookVerificationError("webhook verification request failed") from error
        if response.status_code != 200:
            raise WebhookVerificationError(
                f"webhook verification returned status {response.status_code}"
            )
        challenge = _verification_challenge(response)
        if not hmac.compare_digest(challenge, nonce):
            raise WebhookVerificationError("webhook verification challenge mismatch")
        start_seq = (
            requested_seq
            if requested_seq is not None
            else await asyncio.to_thread(tail_event_seq, self._conn)
        )
        expires_at_utc = format_utc(self._clock.now_utc() + timedelta(milliseconds=resolved_ttl))
        filter_arguments = dict(arguments) if arguments is not None else {}
        record = await asyncio.to_thread(
            create_subscription,
            self._conn,
            event_name=name,
            filter_arguments=filter_arguments,
            callback_url=delivery_url,
            client_secret=delivery_secret,
            expires_at_utc=expires_at_utc,
            clock=self._clock,
            start_seq=start_seq,
        )
        return {
            "resultType": "complete",
            "id": record.subscription_id,
            "refreshBefore": expires_at_utc,
            "cursor": f"cur_{start_seq}",
            "truncated": False,
        }

    async def poll_events(
        self,
        *,
        name: str,
        arguments: Mapping[str, Any] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """Return ordered event envelopes after a stateless cursor."""
        del arguments
        if name not in EVENT_NAMES:
            raise ValueError(f"unknown event name: {name!r}")
        resolved_limit = 50 if limit is None else limit
        if resolved_limit < 1:
            raise ValueError("limit must be >= 1")
        resolved_limit = min(resolved_limit, _MAX_POLL_LIMIT)
        after_seq = parse_event_cursor(cursor) if cursor is not None else 0
        records = await asyncio.to_thread(
            poll_event_records,
            self._conn,
            name,
            after_seq,
            resolved_limit + 1,
        )
        page = records[:resolved_limit]
        has_more = len(records) > resolved_limit
        envelopes = [build_event_envelope(record) for record in page]
        next_cursor = f"cur_{page[-1].seq}" if page else f"cur_{after_seq}"
        return {"events": envelopes, "nextCursor": next_cursor, "hasMore": has_more}

    async def unsubscribe(self, subscription_id: str) -> dict[str, Any]:
        """Idempotently deactivate one webhook subscription."""
        deactivated = await asyncio.to_thread(deactivate_subscription, self._conn, subscription_id)
        return {"id": subscription_id, "unsubscribed": bool(deactivated)}

    def emit_event(self, event_name: str, payload: Mapping[str, Any]) -> McpEventRecord:
        """Atomically append one event and enqueue active subscription deliveries."""
        record = emit_event_sync(self._conn, self._clock, event_name, payload)
        if self._on_event_emitted is not None:
            self._on_event_emitted()
        return record

    def notify_outbox(self) -> None:
        """Wake the outbox consumer after a caller enqueues a durable job."""
        if self._on_event_emitted is not None:
            self._on_event_emitted()


def _verification_challenge(response: httpx.Response) -> str:
    try:
        decoded: object = response.json()
    except ValueError as error:
        raise WebhookVerificationError("webhook verification returned invalid JSON") from error
    if not isinstance(decoded, dict):
        raise WebhookVerificationError("webhook verification body must be an object")
    mapping = cast(Mapping[str, Any], decoded)
    challenge = mapping.get("challenge")
    if not isinstance(challenge, str):
        raise WebhookVerificationError("webhook verification response lacks challenge")
    return challenge


__all__ = [
    "EVENT_DEFINITIONS",
    "EVENT_NAMES",
    "Sep3415EventService",
    "WebhookVerificationError",
    "emit_event_sync",
    "enqueue_pending_subscription_deliveries",
    "list_event_definitions",
]
