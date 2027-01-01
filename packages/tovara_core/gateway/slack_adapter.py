"""Slack Web API Gateway adapter."""

from __future__ import annotations

from typing import Any

from tovara_core.gateway.client import SpritesGatewayClient
from tovara_core.gateway.errors import GatewayTransportError


class SlackGatewayAdapter:
    """Post Slack messages through the zero-secret gateway."""

    def __init__(self, client: SpritesGatewayClient) -> None:
        self._client = client

    async def post_message(
        self,
        *,
        channel: str,
        text: str,
        blocks: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Post a message to a Slack channel."""
        body: dict[str, Any] = {"channel": channel, "text": text}
        if blocks is not None:
            body["blocks"] = blocks
        response = await self._client.request_json(
            "slack",
            "chat.postMessage",
            method="POST",
            json_body=body,
        )
        if response.get("ok") is not True:
            error = response.get("error")
            detail = error if isinstance(error, str) and error else "unknown Slack API error"
            raise GatewayTransportError("client_4xx", 200, f"Slack API rejected message: {detail}")
        return response
