"""SEP-3415 event catalog definitions and shared envelope construction."""

from __future__ import annotations

import json
from typing import Any

from tovara_core.storage import McpEventRecord

EVENT_NAMES: tuple[str, ...] = (
    "drop.product_detected",
    "ig.sizing_inquiry_received",
    "xray.alert_triggered",
    "billing.cap_or_failover_triggered",
)

EVENT_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "drop.product_detected",
        "description": "A synced active Shopify product awaits size-table review.",
        "modes": ["webhook", "poll"],
        "inputSchema": {
            "type": "object",
            "properties": {"product_id": {"type": "string"}},
            "additionalProperties": True,
        },
        "payloadSchema": {
            "type": "object",
            "properties": {
                "product_id": {"type": "string"},
                "title": {"type": "string"},
                "status": {"type": "string"},
                "handle": {"type": ["string", "null"]},
                "has_approved_size_table": {"type": "boolean"},
            },
        },
    },
    {
        "name": "ig.sizing_inquiry_received",
        "description": "An Instagram sizing comment or coalesced DM awaits a reply.",
        "modes": ["webhook", "poll"],
        "inputSchema": {
            "type": "object",
            "properties": {
                "inquiry_id": {"type": "string"},
                "product_id": {"type": "string"},
                "ig_media_id": {"type": "string"},
            },
            "additionalProperties": True,
        },
        "payloadSchema": {
            "type": "object",
            "properties": {
                "inquiry_id": {"type": "string"},
                "source_kind": {"type": "string", "enum": ["comment", "dm"]},
                "ig_media_id": {"type": ["string", "null"]},
                "product_id": {"type": ["string", "null"]},
                "coalesced_text": {"type": ["string", "null"]},
                "sender_reply_target_id": {"type": ["string", "null"]},
                "status": {"type": "string"},
                "session_epoch": {"type": "integer"},
                "received_at_utc": {"type": "string"},
            },
        },
    },
    {
        "name": "xray.alert_triggered",
        "description": "A deterministic margin X-Ray check found a material leak.",
        "modes": ["webhook", "poll"],
        "inputSchema": {
            "type": "object",
            "properties": {"check_id": {"type": "string"}},
            "additionalProperties": True,
        },
        "payloadSchema": {
            "type": "object",
            "properties": {
                "check_id": {"type": "string"},
                "confidence": {"type": "string"},
                "estimated_leak_cents": {"type": "integer"},
                "headline": {"type": "string"},
                "evidence": {"type": "array"},
            },
        },
    },
    {
        "name": "billing.cap_or_failover_triggered",
        "description": "A reply cap or dead-man timeout failover requires attention.",
        "modes": ["webhook", "poll"],
        "inputSchema": {
            "type": "object",
            "properties": {"inquiry_id": {"type": "string"}},
            "additionalProperties": True,
        },
        "payloadSchema": {
            "type": "object",
            "properties": {
                "inquiry_id": {"type": "string"},
                "reason": {"type": "string"},
                "session_epoch": {"type": "integer"},
                "received_at_utc": {"type": "string"},
            },
        },
    },
]


def build_event_envelope(record: McpEventRecord) -> dict[str, Any]:
    """Build the wire envelope for one persisted event record."""
    return {
        "eventId": record.event_id,
        "name": record.event_name,
        "timestamp": record.created_at_utc,
        "data": json.loads(record.payload_json),
        "cursor": f"cur_{record.seq}",
    }
