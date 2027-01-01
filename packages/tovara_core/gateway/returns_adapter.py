"""Read-only gateway adapter for Loop Returns and Redo feeds."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import quote, urlencode, urlsplit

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

    @staticmethod
    def _loop_timestamp(value: datetime) -> str:
        return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")

    def _loop_page_path(self, next_page_url: str) -> str:
        parsed = urlsplit(next_page_url)
        if (parsed.scheme or parsed.netloc) and (
            parsed.scheme != "https" or parsed.hostname != "api.loopreturns.com"
        ):
            raise ValueError("Loop Returns nextPageUrl must target api.loopreturns.com")
        if parsed.path != "/api/v1/warehouse/return/list" or parsed.fragment:
            raise ValueError("Loop Returns nextPageUrl has an unsupported path")
        if not parsed.query:
            raise ValueError("Loop Returns nextPageUrl is missing its query")
        return f"api/v1/warehouse/return/list?{parsed.query}"

    async def fetch_loop_returns(
        self,
        *,
        since_utc: str,
        page: int = 1,
        page_size: int = 100,
        next_page_url: str | None = None,
    ) -> dict[str, Any]:
        """Fetch one safe Loop Returns warehouse page without write operations."""
        if next_page_url is not None:
            path = self._loop_page_path(next_page_url)
            return await self._client.request_json("loop_returns", path)
        try:
            parsed_start = datetime.fromisoformat(since_utc.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError("Loop Returns since_utc must be an ISO-8601 timestamp") from error
        if parsed_start.tzinfo is None:
            parsed_start = parsed_start.replace(tzinfo=UTC)
        start = parsed_start.astimezone(UTC)
        end = self.clock.now_utc().astimezone(UTC)
        start = min(max(start, end - timedelta(days=120)), end)
        query = urlencode(
            {
                "from": self._loop_timestamp(start),
                "to": self._loop_timestamp(end),
                "paginate": "true",
                "pageSize": page_size,
                "page": page,
            },
            quote_via=quote,
        )
        return await self._client.request_json(
            "loop_returns", f"api/v1/warehouse/return/list?{query}"
        )

    async def fetch_redo_returns(
        self, *, since_utc: str, cursor: str | None = None, limit: int = 100
    ) -> dict[str, Any]:
        """Fetch one Redo return page using its optional continuation cursor."""
        store_id = self._client.settings.redo_store_id
        if not store_id:
            raise ValueError("REDO_STORE_ID is required when the Redo connector is configured")
        params: dict[str, str | int] = {"limit": limit}
        if cursor is not None:
            params["after"] = cursor
        del since_utc
        encoded_store_id = quote(store_id, safe="")
        return await self._client.request_json(
            "redo", f"v2.2/stores/{encoded_store_id}/returns?{urlencode(params)}"
        )
