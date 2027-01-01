"""Zero-secret hint-ingress webhook routes for shopify, meta, stripe, and cron."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import sqlite3
from typing import Any, cast

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from services.mcp_api.webhook_extract import WebhookJobSpec, build_job_specs
from tovara_core.clock import Clock
from tovara_core.storage import (
    EventsOutboxRepository,
    StoreConfigRecord,
    StoreConfigRepository,
)

MAX_WEBHOOK_BODY_BYTES = 256 * 1024
_ALLOWED_SOURCES = frozenset({"shopify", "meta", "stripe", "cron"})


def _mapping(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    return None


def _load_store_config(conn: sqlite3.Connection) -> StoreConfigRecord:
    return StoreConfigRepository(conn).get()


def _enqueue_specs(conn: sqlite3.Connection, clock: Clock, specs: list[WebhookJobSpec]) -> int:
    outbox = EventsOutboxRepository(conn)
    for spec in specs:
        outbox.enqueue_outbox_job(spec.kind, spec.payload, clock, dedupe_key=spec.dedupe_key)
    return len(specs)


def _app_conn(request: Request) -> sqlite3.Connection:
    conn: Any = getattr(request.app.state, "conn", None)
    if not isinstance(conn, sqlite3.Connection):
        raise RuntimeError("app.state.conn is not initialized")
    return conn


def _app_clock(request: Request) -> Clock:
    clock: Any = getattr(request.app.state, "clock", None)
    if clock is None:
        raise RuntimeError("app.state.clock is not initialized")
    return cast(Clock, clock)


def _content_length_exceeds_cap(request: Request) -> bool:
    raw_length = request.headers.get("content-length")
    if raw_length is None:
        return False
    try:
        length = int(raw_length.strip())
    except ValueError:
        return False
    return length > MAX_WEBHOOK_BODY_BYTES


def _notify_runner(request: Request) -> None:
    runner: Any = getattr(request.app.state, "runner", None)
    if runner is None:
        return
    notify: Any = getattr(runner, "notify", None)
    if callable(notify):
        notify()


async def verify_meta_webhook(
    ingress_token: str, request: Request
) -> PlainTextResponse | JSONResponse:
    """Verify Meta's webhook challenge without storing a plaintext token."""
    conn = _app_conn(request)
    store = await asyncio.to_thread(_load_store_config, conn)
    expected = (store.webhook_ingress_token_hash or "").strip().lower()
    path_digest = hashlib.sha256(ingress_token.encode("utf-8")).hexdigest()
    if not expected or not hmac.compare_digest(path_digest, expected):
        return JSONResponse(status_code=401, content={"detail": "unauthorized"})
    query = request.query_params
    mode = query.get("hub.mode", "")
    verify_token = query.get("hub.verify_token", "")
    verify_digest = hashlib.sha256(verify_token.encode("utf-8")).hexdigest()
    if mode != "subscribe" or not hmac.compare_digest(verify_digest, expected):
        return JSONResponse(status_code=403, content={"detail": "forbidden"})
    challenge = query.get("hub.challenge")
    if not challenge:
        return JSONResponse(status_code=400, content={"detail": "missing challenge"})
    return PlainTextResponse(
        challenge,
        headers={"Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"},
    )


def create_webhook_router() -> APIRouter:
    """Build the zero-secret webhook hint-ingress router."""
    webhook_router = APIRouter()

    async def ingest_webhook(source: str, ingress_token: str, request: Request) -> JSONResponse:
        if source not in _ALLOWED_SOURCES:
            return JSONResponse(status_code=404, content={"detail": "unknown webhook source"})
        conn = _app_conn(request)
        clock = _app_clock(request)
        store = await asyncio.to_thread(_load_store_config, conn)
        digest = hashlib.sha256(ingress_token.encode("utf-8")).hexdigest()
        expected = (store.webhook_ingress_token_hash or "").strip().lower()
        if not expected or not hmac.compare_digest(digest, expected):
            return JSONResponse(status_code=401, content={"detail": "unauthorized"})
        if _content_length_exceeds_cap(request):
            return JSONResponse(status_code=413, content={"detail": "payload too large"})
        body_buffer = bytearray()
        async for chunk in request.stream():
            body_buffer.extend(chunk)
            if len(body_buffer) > MAX_WEBHOOK_BODY_BYTES:
                return JSONResponse(status_code=413, content={"detail": "payload too large"})
        body = bytes(body_buffer)
        payload: dict[str, Any] = {}
        if source != "cron":
            try:
                decoded: Any = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return JSONResponse(status_code=400, content={"detail": "invalid json"})
            mapping = _mapping(decoded)
            if mapping is None:
                return JSONResponse(status_code=400, content={"detail": "invalid json"})
            payload = mapping
        specs = build_job_specs(source, payload, request.headers.get("x-shopify-topic"))
        enqueued = await asyncio.to_thread(_enqueue_specs, conn, clock, specs)
        _notify_runner(request)
        return JSONResponse(
            status_code=202,
            content={"status": "accepted", "source": source, "enqueued": enqueued},
        )

    webhook_router.add_api_route(
        "/webhooks/{source}/{ingress_token}",
        ingest_webhook,
        methods=["POST"],
        response_model=None,
    )
    webhook_router.add_api_route(
        "/webhooks/meta/{ingress_token}",
        verify_meta_webhook,
        methods=["GET"],
        response_model=None,
    )
    return webhook_router


router = create_webhook_router()
