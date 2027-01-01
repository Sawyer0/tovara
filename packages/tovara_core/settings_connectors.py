"""Parsing helpers for flat and per-service connector configuration."""

from __future__ import annotations

import json
from typing import Any, cast


def normalize_connector_config(value: Any) -> Any:
    """Split legacy flat IDs from normalized service bindings."""
    if not isinstance(value, dict):
        return value
    raw = dict(cast(dict[str, Any], value))
    entries = raw.get("connector_ids", {})
    if not isinstance(entries, dict):
        return cast(Any, value)
    flat_ids: dict[str, str] = {}
    existing_bindings = raw.get("connector_bindings", {})
    if not isinstance(existing_bindings, dict):
        raise ValueError("connector_bindings must be a mapping")
    bindings: dict[str, Any] = dict(cast(dict[str, Any], existing_bindings))
    for service, entry in cast(dict[Any, Any], entries).items():
        if not isinstance(service, str):
            raise ValueError("connector service names must be strings")
        if isinstance(entry, str):
            flat_ids[service] = entry
            if entry.strip():
                bindings.setdefault(service, {"provider": service, "connection_id": entry})
        elif isinstance(entry, dict):
            bindings[service] = entry
        else:
            raise ValueError("connector entries must be strings or binding objects")
    raw["connector_ids"] = flat_ids
    raw["connector_bindings"] = bindings
    return raw


def parse_connector_json(raw_value: str) -> dict[str, Any]:
    """Decode an environment CONNECTOR_IDS JSON mapping."""
    try:
        decoded = json.loads(raw_value)
    except json.JSONDecodeError as error:
        raise RuntimeError("CONNECTOR_IDS must be a JSON object") from error
    if not isinstance(decoded, dict):
        raise RuntimeError("CONNECTOR_IDS must be a JSON object")
    return cast(dict[str, Any], decoded)


def parse_connector_bindings_json(raw_value: str) -> dict[str, Any]:
    """Decode an environment CONNECTOR_BINDINGS JSON mapping."""
    try:
        decoded = json.loads(raw_value)
    except json.JSONDecodeError as error:
        raise RuntimeError("CONNECTOR_BINDINGS must be a JSON object") from error
    if not isinstance(decoded, dict):
        raise RuntimeError("CONNECTOR_BINDINGS must be a JSON object")
    return cast(dict[str, Any], decoded)
