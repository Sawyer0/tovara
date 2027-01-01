"""Read-only gateway adapter for Loop Returns and Redo feeds."""

from __future__ import annotations

from typing import Any, Literal
from urllib.parse import urlencode

from tovara_core.clock import Clock
from tovara_core.gateway.client import SpritesGatewayClient

ReturnProvider = Literal["loop_returns", "redo"]


class ReturnsGatewayAdapter:
    """Fetch structured return pages through configured Sprites Connectors."""

    def __init__(self, client: SpritesGatewayClient) -> None:
        self._client = client

    @property
    def clock(self) -> Clock:
        """Expose the injected client clock for deterministic lookback bounds."""
        return self._client.clock

    def configured_providers(self) -> tuple[ReturnProvider, ...]:
        return tuple(
            provider for provider in ("loop_returns", "redo") if self._client.has_binding(provider)
        )

    async def fetch_loop_returns(self, *, since_utc: str, page: int = 1) -> dict[str, Any]:
        """Fetch one Loop Returns warehouse page without write operations."""
        query = urlencode({"from": since_utc, "page": page})
        return await self._client.request_json(
            "loop_returns", f"api/v1/warehouse/return/list?{query}"
        )

    async def fetch_redo_returns(
        self, *, since_utc: str, cursor: str | None = None
    ) -> dict[str, Any]:
        """Fetch one Redo return page using its optional continuation cursor."""
        params = {"created_after": since_utc}
        if cursor is not None:
            params["cursor"] = cursor
        return await self._client.request_json("redo", f"v1/returns?{urlencode(params)}")
