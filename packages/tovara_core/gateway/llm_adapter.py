"""OpenAI-compatible LLM Gateway adapter."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from tovara_core.gateway.client import SpritesGatewayClient


class LlmGatewayAdapter:
    """Call chat-completion endpoints through the gateway."""

    def __init__(self, client: SpritesGatewayClient) -> None:
        self._client = client

    async def chat_completion(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        max_tokens: int = 800,
        timeout_seconds: float = 10.0,
        temperature: float | None = None,
        response_format: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Request a chat completion with optional temperature and response format."""
        body: dict[str, Any] = {
            "model": model,
            "messages": [dict(message) for message in messages],
            "max_tokens": max_tokens,
        }
        if temperature is not None:
            body["temperature"] = temperature
        if response_format is not None:
            body["response_format"] = dict(response_format)
        return await self._client.request_json(
            "llm",
            "chat/completions",
            method="POST",
            json_body=body,
            timeout_seconds=timeout_seconds,
        )
