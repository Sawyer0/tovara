"""In-Sprite Turnkey autopilot event subscriber gated strictly to paid_turnkey."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Mapping
from typing import Any

from tovara_core.actions import ActionTokenActionType, ActionTokenService
from tovara_core.clock import Clock
from tovara_core.facade import McpCoreFacade
from tovara_core.gateway import (
    LlmGatewayAdapter,
    ResendGatewayAdapter,
    SlackGatewayAdapter,
    SpritesGatewayClient,
)
from tovara_core.settings import validate_public_https_url
from tovara_core.storage import SizingInquiryRepository, StoreConfigRecord, StoreConfigRepository

from .decider import TurnkeyDecider
from .notifications import (
    build_action_url,
    send_drop_approval_notification,
    send_xray_alert_notification,
)

_ACTION_TOKEN_TTL_SECONDS = 7 * 24 * 60 * 60


def _load_store(conn: sqlite3.Connection) -> StoreConfigRecord:
    return StoreConfigRepository(conn).get()


def _latest_size_table_id(conn: sqlite3.Connection, product_id: str) -> str | None:
    tables = SizingInquiryRepository(conn).list_size_tables_for_product(product_id)
    return tables[0].size_table_id if tables else None


def _mint_action_token(
    conn: sqlite3.Connection, clock: Clock, action_type: ActionTokenActionType, target_id: str
) -> str:
    return ActionTokenService(conn, clock).mint_token(
        action_type, target_id, _ACTION_TOKEN_TTL_SECONDS
    )


class TurnkeyAutopilotSubscriber:
    """Consume facade events and run Turnkey flows only for paid_turnkey stores."""

    def __init__(
        self,
        facade: McpCoreFacade,
        *,
        llm_adapter: LlmGatewayAdapter | None = None,
        slack_adapter: SlackGatewayAdapter | None = None,
        resend_adapter: ResendGatewayAdapter | None = None,
        base_url: str | None = None,
        gateway_client: SpritesGatewayClient | None = None,
    ) -> None:
        self._facade = facade
        self._llm_adapter = llm_adapter
        self._slack_adapter = slack_adapter
        self._resend_adapter = resend_adapter
        self._base_url = base_url
        self._owned_gateway = gateway_client
        self._decider: TurnkeyDecider | None = None

    def _gateway(self) -> SpritesGatewayClient:
        if self._owned_gateway is None:
            self._owned_gateway = SpritesGatewayClient(
                self._facade.settings, clock=self._facade.clock
            )
        return self._owned_gateway

    def _ensure_llm_adapter(self) -> LlmGatewayAdapter:
        if self._llm_adapter is None:
            self._llm_adapter = LlmGatewayAdapter(self._gateway())
        return self._llm_adapter

    def _ensure_slack_adapter(self) -> SlackGatewayAdapter:
        if self._slack_adapter is None:
            self._slack_adapter = SlackGatewayAdapter(self._gateway())
        return self._slack_adapter

    def _ensure_resend_adapter(self) -> ResendGatewayAdapter:
        if self._resend_adapter is None:
            self._resend_adapter = ResendGatewayAdapter(self._gateway())
        return self._resend_adapter

    async def aclose(self) -> None:
        if self._owned_gateway is not None:
            gateway = self._owned_gateway
            self._owned_gateway = None
            await gateway.aclose()

    def _resolve_base_url(self, payload: Mapping[str, Any]) -> str:
        raw = payload.get("base_url")
        fallback = (self._base_url or "").strip() or self._facade.settings.public_base_url
        candidate = raw.strip() if isinstance(raw, str) and raw.strip() else fallback
        return validate_public_https_url(
            candidate,
            app_env=self._facade.settings.app_env,
            allow_query_fragment=False,
        )

    async def handle_event(self, event_name: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Gate by paid_turnkey tier before any adapter or Connector call."""
        try:
            store = await asyncio.to_thread(_load_store, self._facade.conn)
        except Exception as error:
            return {
                "handled": False,
                "reason": "store_config_unavailable",
                "error": type(error).__name__,
            }
        if store.plan_tier != "paid_turnkey":
            return {"handled": False, "reason": "plan_tier_not_paid_turnkey"}
        if event_name == "ig.sizing_inquiry_received":
            return await self._handle_inquiry_event(payload)
        if event_name == "drop.product_detected":
            return await self._handle_drop_event(payload, store, event_name)
        if event_name == "xray.alert_triggered":
            return await self._handle_xray_event(payload, store, event_name)
        return {"handled": False, "reason": "unsupported_event", "event_name": event_name}

    async def _handle_inquiry_event(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        inquiry_id = payload.get("inquiry_id")
        if not isinstance(inquiry_id, str) or not inquiry_id:
            return {"handled": False, "reason": "missing_inquiry_id"}
        try:
            if self._decider is None:
                self._decider = TurnkeyDecider(self._facade, self._ensure_llm_adapter())
            result = await self._decider.handle_inquiry(inquiry_id)
        except Exception as error:
            return {
                "handled": False,
                "event_name": "ig.sizing_inquiry_received",
                "inquiry_id": inquiry_id,
                "reason": "decider_failed",
                "error": type(error).__name__,
            }
        return {"handled": True, "event_name": "ig.sizing_inquiry_received", **result}

    async def _handle_drop_event(
        self,
        payload: Mapping[str, Any],
        store: StoreConfigRecord,
        event_name: str,
    ) -> dict[str, Any]:
        product_id = payload.get("product_id")
        if not isinstance(product_id, str) or not product_id:
            return {"handled": False, "reason": "missing_product_id"}
        title_raw = payload.get("title")
        product_title = title_raw if isinstance(title_raw, str) and title_raw else product_id
        table_raw = payload.get("size_table_id")
        size_table_id: str | None = table_raw if isinstance(table_raw, str) and table_raw else None
        try:
            base_url = self._resolve_base_url(payload)
            if size_table_id is None:
                size_table_id = await asyncio.to_thread(
                    _latest_size_table_id, self._facade.conn, product_id
                )
            token = await asyncio.to_thread(
                _mint_action_token,
                self._facade.conn,
                self._facade.clock,
                "approve_size_table",
                size_table_id or product_id,
            )
            action_url = build_action_url(base_url, token)
            notification = await send_drop_approval_notification(
                slack_adapter=self._ensure_slack_adapter(),
                resend_adapter=self._ensure_resend_adapter(),
                store=store,
                product_id=product_id,
                product_title=product_title,
                action_url=action_url,
                size_table_id=size_table_id,
            )
        except Exception as error:
            return {
                "handled": False,
                "event_name": event_name,
                "product_id": product_id,
                "reason": "notification_failed",
                "error": type(error).__name__,
            }
        return {
            "handled": True,
            "event_name": event_name,
            "product_id": product_id,
            "size_table_id": size_table_id,
            "action_type": "approve_size_table",
            "notification": notification,
        }

    async def _handle_xray_event(
        self,
        payload: Mapping[str, Any],
        store: StoreConfigRecord,
        event_name: str,
    ) -> dict[str, Any]:
        check_id = payload.get("check_id")
        if not isinstance(check_id, str) or not check_id:
            return {"handled": False, "reason": "missing_check_id"}
        headline_raw = payload.get("headline")
        headline = headline_raw if isinstance(headline_raw, str) and headline_raw else check_id
        leak_raw = payload.get("estimated_leak_cents")
        estimated_leak = (
            leak_raw if isinstance(leak_raw, int) and not isinstance(leak_raw, bool) else 0
        )
        confidence_raw = payload.get("confidence")
        confidence = confidence_raw if isinstance(confidence_raw, str) else None
        try:
            base_url = self._resolve_base_url(payload)
            token = await asyncio.to_thread(
                _mint_action_token,
                self._facade.conn,
                self._facade.clock,
                "pause_outbound",
                "store_config",
            )
            action_url = build_action_url(base_url, token)
            notification = await send_xray_alert_notification(
                slack_adapter=self._ensure_slack_adapter(),
                resend_adapter=self._ensure_resend_adapter(),
                store=store,
                check_id=check_id,
                headline=headline,
                estimated_leak_cents=estimated_leak,
                action_url=action_url,
                confidence=confidence,
            )
        except Exception as error:
            return {
                "handled": False,
                "event_name": event_name,
                "check_id": check_id,
                "reason": "notification_failed",
                "error": type(error).__name__,
            }
        return {
            "handled": True,
            "event_name": event_name,
            "check_id": check_id,
            "action_type": "pause_outbound",
            "notification": notification,
        }
