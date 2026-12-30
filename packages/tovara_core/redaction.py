"""Redact secrets, authorization headers, capability tokens, and PII from logs."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast

_REDACTED = "[REDACTED]"

_COOKIE_HEADER = re.compile(r"(?i)\b((?:set-)?cookie)\b[\"']?\s*([:=])\s*[\"']?[^\r\n\"']+[\"']?")
_WEBHOOK_SIGNATURE_HEADER = re.compile(
    r"(?i)\b(webhook[_-]signature)\b[\"']?\s*([:=])\s*[\"']?[^\r\n\"']+[\"']?"
)
_AUTHORIZATION_HEADER = re.compile(
    r"(?i)\b(authorization)\b[\"']?\s*([:=])\s*"
    r"[\"']?(?:(?:Bearer|Basic|Digest|Token)\s+)?[A-Za-z0-9._~+/=-]+[\"']?"
)
_BEARER_OR_BASIC = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+")
_ACTION_PATH = re.compile(r"(?i)(/actions/)([A-Za-z0-9._~-]+)")
_WEBHOOK_PATH = re.compile(r"(?i)(/webhooks/[A-Za-z0-9_-]+/)([^/\s'\"?#]+)")
_QUERY_SECRET = re.compile(
    r"(?i)([?&][A-Za-z0-9_-]*(?:token|secret|key|signature|password|capability)=)"
    r"([^&\s'\"#]+)"
)
_KEY_VALUE_SECRET = re.compile(
    r"(?i)\b([A-Za-z0-9_-]*(?:token|secret|key|password|signature|credential))\b"
    r"(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&\"']+)"
)
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_SENSITIVE_KEY = re.compile(
    r"(?:authorization|cookie|token|secret|password|signature|credential|"
    r"api[_-]?key|private[_-]?key|email|phone)",
    re.IGNORECASE,
)


def redact_text(value: str) -> str:
    """Return text with sensitive headers, tokens, secrets, and emails scrubbed."""
    redacted = _COOKIE_HEADER.sub(
        lambda match: f"{match.group(1)}{match.group(2)} {_REDACTED}", value
    )
    redacted = _WEBHOOK_SIGNATURE_HEADER.sub(
        lambda match: f"{match.group(1)}{match.group(2)} {_REDACTED}", redacted
    )
    redacted = _AUTHORIZATION_HEADER.sub(
        lambda match: f"{match.group(1)}{match.group(2)} {_REDACTED}", redacted
    )
    redacted = _BEARER_OR_BASIC.sub(lambda match: f"{match.group(1)} {_REDACTED}", redacted)
    redacted = _ACTION_PATH.sub(lambda match: f"{match.group(1)}{_REDACTED}", redacted)
    redacted = _WEBHOOK_PATH.sub(lambda match: f"{match.group(1)}{_REDACTED}", redacted)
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
    if isinstance(value, set | frozenset):
        return [_redact_value(item) for item in cast(set[Any] | frozenset[Any], value)]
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
