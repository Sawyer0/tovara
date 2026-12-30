"""Classified transport errors for the Sprites Connector Gateway client."""

from __future__ import annotations

from typing import Literal

GatewayErrorKind = Literal[
    "pre_connect",
    "rate_limited",
    "post_connect_5xx",
    "timeout",
    "client_4xx",
]


class GatewayTransportError(Exception):
    """A gateway failure tagged with a retry/classification kind."""

    def __init__(self, kind: GatewayErrorKind, status_code: int | None, message: str) -> None:
        super().__init__(message)
        self.kind: GatewayErrorKind = kind
        self.status_code: int | None = status_code
        self.message: str = message
