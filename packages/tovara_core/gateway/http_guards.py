"""HTTP header and retry guards for the Sprites Gateway client."""

from __future__ import annotations

import math

_FORBIDDEN_AUTH_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "x-authorization",
        "x-shopify-access-token",
        "x-api-key",
        "cookie",
    }
)


def sanitize_headers(headers: dict[str, str] | None) -> dict[str, str]:
    """Remove authentication headers so credentials stay in Fly Connectors."""
    if headers is None:
        return {}
    return {
        name: value
        for name, value in headers.items()
        if name.lower() not in _FORBIDDEN_AUTH_HEADERS
    }


def parse_retry_after(raw_header: str | None) -> float | None:
    """Parse a finite non-negative Retry-After number of seconds."""
    if raw_header is None:
        return None
    try:
        seconds = float(raw_header.strip())
    except ValueError:
        return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return seconds
