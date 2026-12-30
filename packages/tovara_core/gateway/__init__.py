"""Sprites Connector Gateway client, adapters, pacing, and task holds."""

from __future__ import annotations

from tovara_core.gateway.client import SpritesGatewayClient
from tovara_core.gateway.errors import GatewayErrorKind, GatewayTransportError
from tovara_core.gateway.llm_adapter import LlmGatewayAdapter
from tovara_core.gateway.meta_adapter import MetaGatewayAdapter
from tovara_core.gateway.pacers import (
    MetaCommentPacer,
    MetaReadPacer,
    ShopifyCostPacer,
    SleepFn,
)
from tovara_core.gateway.resend_adapter import ResendGatewayAdapter
from tovara_core.gateway.shopify_adapter import ShopifyGatewayAdapter
from tovara_core.gateway.slack_adapter import SlackGatewayAdapter
from tovara_core.gateway.sprite_task_hold import SpriteTaskHoldClient
from tovara_core.gateway.stripe_adapter import StripeGatewayAdapter

__all__ = [
    "GatewayErrorKind",
    "GatewayTransportError",
    "LlmGatewayAdapter",
    "MetaCommentPacer",
    "MetaGatewayAdapter",
    "MetaReadPacer",
    "ResendGatewayAdapter",
    "ShopifyCostPacer",
    "ShopifyGatewayAdapter",
    "SlackGatewayAdapter",
    "SleepFn",
    "SpritesGatewayClient",
    "SpriteTaskHoldClient",
    "StripeGatewayAdapter",
]
