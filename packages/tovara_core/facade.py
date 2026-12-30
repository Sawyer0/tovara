"""Async MCP core facade orchestrating all seven deterministic Tovara tools."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Mapping
from typing import Any

import httpx

from tovara_core.clock import Clock
from tovara_core.events import Sep3415EventService
from tovara_core.facade_dispatch import (
    approve_size_table,
    extract_draft_table,
    pause_outbound,
)
from tovara_core.facade_reply import escalate_inquiry_with_alerts, send_sizing_reply
from tovara_core.facade_shopify import apply_shopify_sync, fetch_shopify_nodes
from tovara_core.facade_xray import build_xray_alert_payload, serialize_checks
from tovara_core.gateway import (
    MetaGatewayAdapter,
    ResendGatewayAdapter,
    ShopifyGatewayAdapter,
    SlackGatewayAdapter,
    SpritesGatewayClient,
    StripeGatewayAdapter,
)
from tovara_core.settings import TovaraSettings
from tovara_core.storage import StoreConfigRepository
from tovara_core.xray import run_all_xray_checks


class McpCoreFacade:
    """Thin async orchestration over sync repositories, adapters, and policy gates."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        settings: TovaraSettings,
        clock: Clock,
        *,
        gateway_client: SpritesGatewayClient | None = None,
        http_transport: httpx.AsyncBaseTransport | None = None,
        event_service: Sep3415EventService | None = None,
    ) -> None:
        self._conn = conn
        self._settings = settings
        self._clock = clock
        self._owns_gateway = gateway_client is None
        self._gateway = (
            gateway_client
            if gateway_client is not None
            else SpritesGatewayClient(settings, clock=clock, transport=http_transport)
        )
        try:
            store = StoreConfigRepository(conn).get()
            ig_user_id = store.ig_user_id
        except LookupError:
            ig_user_id = None
        self._shopify = ShopifyGatewayAdapter(self._gateway)
        self._meta = MetaGatewayAdapter(self._gateway, ig_user_id=ig_user_id)
        self._slack = SlackGatewayAdapter(self._gateway)
        self._resend = ResendGatewayAdapter(self._gateway)
        self._stripe = StripeGatewayAdapter(self._gateway, provider=self._settings.stripe_provider)
        self._owns_event_service = event_service is None
        self._event_service = (
            event_service
            if event_service is not None
            else Sep3415EventService(conn, settings, clock, http_transport=http_transport)
        )

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    @property
    def settings(self) -> TovaraSettings:
        return self._settings

    @property
    def clock(self) -> Clock:
        return self._clock

    @property
    def event_service(self) -> Sep3415EventService:
        return self._event_service

    @property
    def shopify_adapter(self) -> ShopifyGatewayAdapter:
        return self._shopify

    @property
    def meta_adapter(self) -> MetaGatewayAdapter:
        return self._meta

    @property
    def slack_adapter(self) -> SlackGatewayAdapter:
        return self._slack

    @property
    def resend_adapter(self) -> ResendGatewayAdapter:
        return self._resend

    @property
    def stripe_adapter(self) -> StripeGatewayAdapter:
        return self._stripe

    async def aclose(self) -> None:
        if self._owns_gateway:
            await self._gateway.aclose()
        if self._owns_event_service:
            await self._event_service.aclose()

    async def sync_shopify_store(self, lookback_days: int = 90) -> dict[str, Any]:
        product_nodes, order_nodes = await fetch_shopify_nodes(
            self._shopify, lookback_days=lookback_days
        )
        return await asyncio.to_thread(
            apply_shopify_sync,
            self._conn,
            self._settings,
            self._clock,
            self._event_service,
            product_nodes,
            order_nodes,
        )

    async def run_margin_xray(
        self, refresh_sync: bool = False, emit_alert: bool = False
    ) -> dict[str, Any]:
        if refresh_sync:
            await self.sync_shopify_store()
        envelopes = await asyncio.to_thread(
            run_all_xray_checks, self._conn, self._settings, self._clock, "manual"
        )
        checks = serialize_checks(envelopes)
        alert_emitted = False
        if emit_alert:
            payload = build_xray_alert_payload(envelopes, self._settings)
            if payload is not None:
                await self.emit_event("xray.alert_triggered", payload)
                alert_emitted = True
        return {"checks": checks, "alert_emitted": alert_emitted}

    async def extract_product_size_table(
        self,
        product_id: str,
        raw_techpack_text: str | None = None,
        ig_media_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        record = await asyncio.to_thread(
            extract_draft_table,
            self._conn,
            self._clock,
            product_id,
            raw_techpack_text,
            ig_media_ids,
        )
        return record.model_dump()

    async def approve_drop_size_table(
        self,
        size_table_id: str,
        confirm_arm_live_ig: bool,
        fit_notes_override: str | None = None,
        ig_media_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        record = await asyncio.to_thread(
            approve_size_table,
            self._conn,
            self._clock,
            size_table_id,
            confirm_arm_live_ig,
            fit_notes_override,
            ig_media_ids,
        )
        return record.model_dump()

    async def send_ig_sizing_reply(
        self,
        inquiry_id: str,
        idempotency_key: str,
        recommended_size: str,
        variant_id: str,
        cited_measurements_cm: Mapping[str, float],
        reply_text: str,
    ) -> dict[str, Any]:
        return await send_sizing_reply(
            self._conn,
            self._settings,
            self._clock,
            self._meta,
            inquiry_id=inquiry_id,
            idempotency_key=idempotency_key,
            recommended_size=recommended_size,
            variant_id=variant_id,
            cited_measurements_cm=cited_measurements_cm,
            reply_text=reply_text,
        )

    async def escalate_ig_inquiry(
        self, inquiry_id: str, reason: str, summary: str
    ) -> dict[str, Any]:
        return await escalate_inquiry_with_alerts(
            self._conn,
            self._clock,
            self._slack,
            self._resend,
            inquiry_id=inquiry_id,
            reason=reason,
            summary=summary,
        )

    async def set_outbound_pause(self, paused: bool, reason: str) -> dict[str, Any]:
        updated = await asyncio.to_thread(pause_outbound, self._conn, self._clock, paused, reason)
        return updated.model_dump()

    async def emit_event(self, event_name: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        record = await asyncio.to_thread(self._event_service.emit_event, event_name, payload)
        return {
            "seq": record.seq,
            "event_id": record.event_id,
            "event_name": record.event_name,
            "created_at_utc": record.created_at_utc,
        }

    async def poll_events(
        self,
        *,
        name: str,
        arguments: Mapping[str, Any] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        return await self._event_service.poll_events(
            name=name, arguments=arguments, cursor=cursor, limit=limit
        )
