"""Live Sprite app composition, including the isolated Turnkey subscriber."""

from __future__ import annotations

from collections.abc import Callable

import httpx
from fastapi import FastAPI
from services.mcp_api.main import create_sprite_app
from services.turnkey_client import TurnkeyAutopilotSubscriber

from tovara_core.clock import Clock
from tovara_core.events.turnkey_port import TurnkeyEventConsumer
from tovara_core.facade import McpCoreFacade
from tovara_core.gateway import (
    LlmGatewayAdapter,
    ResendGatewayAdapter,
    SlackGatewayAdapter,
    SpritesGatewayClient,
)
from tovara_core.settings import TovaraSettings


def create_live_sprite_app(
    settings: TovaraSettings | None = None,
    clock: Clock | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
    turnkey_consumer_factory: Callable[[McpCoreFacade], TurnkeyEventConsumer] | None = None,
) -> FastAPI:
    """Compose the production app with a paid-tier Turnkey event consumer."""

    def build_default_consumer(facade: McpCoreFacade) -> TurnkeyEventConsumer:
        gateway = SpritesGatewayClient(
            facade.settings,
            clock=facade.clock,
            transport=http_transport,
        )
        return TurnkeyAutopilotSubscriber(
            facade,
            llm_adapter=LlmGatewayAdapter(gateway),
            slack_adapter=SlackGatewayAdapter(gateway),
            resend_adapter=ResendGatewayAdapter(gateway),
            gateway_client=gateway,
        )

    resolved_factory = turnkey_consumer_factory or build_default_consumer
    return create_sprite_app(
        settings=settings,
        clock=clock,
        http_transport=http_transport,
        turnkey_consumer_factory=resolved_factory,
    )
