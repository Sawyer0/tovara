"""Core-owned port for optional paid Turnkey event handling."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol


class TurnkeyEventConsumer(Protocol):
    """Consume a paid Turnkey event without coupling core to its service."""

    async def handle_event(self, event_name: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Handle one event and return a JSON-compatible outcome."""
        ...

    async def aclose(self) -> None:
        """Close owned consumer resources."""
        ...
