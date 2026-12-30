"""Best-effort Fly Sprite task-hold client over the local Unix domain socket.

Wire protocol (HTTP/1.1 over ``/.sprite/api.sock``):

* Acquire or refresh a hold: ``PUT http://localhost/v1/task-holds/{hold_name}``
* Release a hold: ``DELETE http://localhost/v1/task-holds/{hold_name}``

The hold keeps the Sprite alive across active outbox timers such as 3s DM
debounces and 180s dead-man timers. Every call is best-effort: a missing or
non-socket path, transport error, or non-success response is silently ignored
so outbox processing never crashes.
"""

from __future__ import annotations

import stat
from pathlib import Path
from urllib.parse import quote

import httpx

from tovara_core.clock import Clock

_DEFAULT_SOCKET_PATH = Path("/.sprite/api.sock")


class SpriteTaskHoldClient:
    """Register, refresh, and release Sprite task holds when the socket exists."""

    def __init__(
        self,
        socket_path: Path | str | None = None,
        *,
        clock: Clock | None = None,
    ) -> None:
        # ``clock`` remains an optional compatibility argument; holds carry no timestamps.
        self._socket_path = _DEFAULT_SOCKET_PATH if socket_path is None else Path(socket_path)

    def _socket_available(self) -> bool:
        try:
            mode = self._socket_path.stat().st_mode
        except OSError:
            return False
        return stat.S_ISSOCK(mode)

    async def _send(self, method: str, hold_name: str) -> None:
        if not self._socket_available():
            return
        quoted_name = quote(hold_name, safe="")
        url = f"http://localhost/v1/task-holds/{quoted_name}"
        transport = httpx.AsyncHTTPTransport(uds=str(self._socket_path))
        try:
            async with httpx.AsyncClient(transport=transport, timeout=1.0) as client:
                response = await client.request(method, url)
                response.raise_for_status()
        except (httpx.HTTPError, OSError):
            return

    async def acquire_or_refresh(self, hold_name: str = "tovara-outbox") -> None:
        """Send ``PUT /v1/task-holds/{hold_name}`` to acquire or heartbeat a hold."""
        await self._send("PUT", hold_name)

    async def release(self, hold_name: str = "tovara-outbox") -> None:
        """Send ``DELETE /v1/task-holds/{hold_name}`` to release an active hold."""
        await self._send("DELETE", hold_name)
