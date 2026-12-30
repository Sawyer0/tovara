"""Redact secrets, authorization headers, capability tokens, and PII from logs."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast

_REDACTED = "[REDACTED]"

_AUTHORIZATION_HEADER = re.compile(
    r"(?i)\b(authorization|cookie|set-cookie)\b[\"']?\s*([:=])\s*"
    r"[\"']?(?:(?:Bearer|Basic|Digest|Token)\s+)?[A-Za-z0-9._~+/=-]+[\"']?"
)
_BEARER_OR_BASIC = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+")
_ACTION_PATH = re.compile(r"(?i)(/actions/)([A-Za-z0-9._~-]+)")
_QUERY_SECRET = re.compile(
    r"(?i)([?&](?:token|secret|capability|access_token|api_key|key)=)([^&\s'\"#]+)"
)
_KEY_VALUE_SECRET = re.compile(
    r"(?i)\b(client_secret|refresh_token|access_token|webhook_secret|"
    r"webhook[_-]?signature|signature|secret|token|api[_-]?key|password)\b"
    r"(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;\"']+)"
)
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_SENSITIVE_KEY = re.compile(
    r"(?:authorization|cookie|token|secret|password|signature|credential|"
    r"api[_-]?key|private[_-]?key|email|phone)",
    re.IGNORECASE,
)


def redact_text(value: str) -> str:
    """Return text with sensitive headers, tokens, secrets, and emails scrubbed."""
    redacted = _AUTHORIZATION_HEADER.sub(
        lambda match: f"{match.group(1)}{match.group(2)} {_REDACTED}", value
    )
    redacted = _BEARER_OR_BASIC.sub(lambda match: f"{match.group(1)} {_REDACTED}", redacted)
    redacted = _ACTION_PATH.sub(lambda match: f"{match.group(1)}{_REDACTED}", redacted)
    redacted = _QUERY_SECRET.sub(lambda match: f"{match.group(1)}{_REDACTED}", redacted)
    redacted = _KEY_VALUE_SECRET.sub(
        lambda match: f"{match.group(1)}{match.group(2)}{_REDACTED}", redacted
    )
    return _EMAIL.sub(_REDACTED, redacted)


def _is_sensitive_key(key: str) -> bool:
    return _SENSITIVE_KEY.search(key) is not None


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return redact_mapping(cast(Mapping[str, Any], value))
    if isinstance(value, list | tuple):
        return [_redact_value(item) for item in cast(list[Any] | tuple[Any, ...], value)]
    return value


def redact_mapping(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Return a recursively redacted copy of a structured mapping payload."""
    redacted: dict[str, Any] = {}
    for key, value in payload.items():
        key_text = str(key)
        if _is_sensitive_key(key_text):
            redacted[key_text] = _REDACTED
        else:
            redacted[key_text] = _redact_value(value)
    return redacted
