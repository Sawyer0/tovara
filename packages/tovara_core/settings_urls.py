"""Validation for public callback and action URLs."""

from __future__ import annotations

from typing import Literal
from urllib.parse import urlsplit


def validate_public_https_url(
    raw_url: str,
    *,
    app_env: Literal["local", "staging", "production"],
    allow_query_fragment: bool = True,
) -> str:
    """Require https URLs, allowing local http hosts only when app_env is local."""
    stripped = raw_url.strip()
    if not stripped:
        raise ValueError("URL must be non-empty")
    if "\\" in stripped or any(
        char.isspace() or ord(char) < 32 or ord(char) == 127 for char in stripped
    ):
        raise ValueError("URL must not contain backslashes, whitespace, or control characters")
    parsed = urlsplit(stripped)
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError("URL must not include userinfo credentials")
    if parsed.netloc.endswith(":"):
        raise ValueError("URL must not end with an empty port")
    if parsed.port == 0:
        raise ValueError("URL port must be between 1 and 65535")
    hostname = parsed.hostname
    if not parsed.netloc or not hostname:
        raise ValueError("URL must include a host")
    if not allow_query_fragment and (
        parsed.query or parsed.fragment or "?" in stripped or "#" in stripped
    ):
        raise ValueError("Base URL must not include query parameters or a fragment")
    if parsed.scheme == "https":
        return stripped
    if (
        app_env == "local"
        and parsed.scheme == "http"
        and hostname
        in {
            "localhost",
            "127.0.0.1",
            "testserver",
        }
    ):
        return stripped
    raise ValueError("URL must use the https scheme")
