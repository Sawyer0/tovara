"""Slack Web API Gateway adapter."""

from __future__ import annotations

from typing import Any

from tovara_core.gateway.client import SpritesGatewayClient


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
        return await self._client.request_json(
            "slack",
            "chat.postMessage",
            method="POST",
            json_body=body,
        )
