"""FastMCP ServerExtension implementing the official SEP-3415 events methods."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

from fastmcp.server.extensions import MethodBinding, ServerExtension
from mcp.server.context import ServerRequestContext
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS, RequestParams
from pydantic import BaseModel, ConfigDict, Field

from tovara_core.events import (
    Sep3415EventService,
    SsrfBlockedError,
    WebhookVerificationError,
)


class EventsListParams(RequestParams):
    """Params for ``events/list``."""

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    cursor: str | None = None


class DeliveryTarget(BaseModel):
    """Webhook delivery target supplied by the subscriber."""

    url: str
    secret: str


class EventsSubscribeParams(RequestParams):
    """Params for ``events/subscribe``."""

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    name: str
    arguments: dict[str, Any] | None = None
    delivery: DeliveryTarget
    cursor: str | None = None
    ttl_ms: int | None = Field(default=None, alias="ttlMs")


class EventsPollParams(RequestParams):
    """Params for stateless ``events/poll``."""

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    name: str
    arguments: dict[str, Any] | None = None
    cursor: str | None = None
    limit: int | None = None


class EventsUnsubscribeParams(RequestParams):
    """Params for ``events/unsubscribe``."""

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    id: str


class McpEventsExtension(ServerExtension):
    """SEP-3415 event discovery, subscription, polling, and unsubscribe methods."""

    identifier = "io.modelcontextprotocol/events"

    def __init__(self, service: Sep3415EventService) -> None:
        self._service = service

    def methods(self) -> Sequence[MethodBinding]:
        return (
            MethodBinding(
                method="events/list",
                params_type=EventsListParams,
                handler=self._handle_list,
                protocol_versions=None,
            ),
            MethodBinding(
                method="events/subscribe",
                params_type=EventsSubscribeParams,
                handler=self._handle_subscribe,
                protocol_versions=None,
            ),
            MethodBinding(
                method="events/poll",
                params_type=EventsPollParams,
                handler=self._handle_poll,
                protocol_versions=None,
            ),
            MethodBinding(
                method="events/unsubscribe",
                params_type=EventsUnsubscribeParams,
                handler=self._handle_unsubscribe,
                protocol_versions=None,
            ),
        )

    @staticmethod
    def _invalid_params(error: Exception) -> MCPError:
        return MCPError(code=INVALID_PARAMS, message=str(error))

    async def _handle_list(
        self, _ctx: ServerRequestContext[Any, Any], _params: EventsListParams
    ) -> dict[str, Any]:
        try:
            definitions = await asyncio.to_thread(self._service.list_event_definitions)
        except (SsrfBlockedError, WebhookVerificationError, ValueError) as error:
            raise self._invalid_params(error) from error
        return {"events": definitions}

    async def _handle_subscribe(
        self, _ctx: ServerRequestContext[Any, Any], params: EventsSubscribeParams
    ) -> dict[str, Any]:
        try:
            return await self._service.subscribe_webhook(
                name=params.name,
                delivery_url=params.delivery.url,
                delivery_secret=params.delivery.secret,
                arguments=params.arguments,
                cursor=params.cursor,
                ttl_ms=params.ttl_ms,
            )
        except (SsrfBlockedError, WebhookVerificationError, ValueError) as error:
            raise self._invalid_params(error) from error

    async def _handle_poll(
        self, _ctx: ServerRequestContext[Any, Any], params: EventsPollParams
    ) -> dict[str, Any]:
        try:
            return await self._service.poll_events(
                name=params.name,
                arguments=params.arguments,
                cursor=params.cursor,
                limit=params.limit,
            )
        except (SsrfBlockedError, WebhookVerificationError, ValueError) as error:
            raise self._invalid_params(error) from error

    async def _handle_unsubscribe(
        self, _ctx: ServerRequestContext[Any, Any], params: EventsUnsubscribeParams
    ) -> dict[str, Any]:
        try:
            return await self._service.unsubscribe(params.id)
        except (SsrfBlockedError, WebhookVerificationError, ValueError) as error:
            raise self._invalid_params(error) from error
