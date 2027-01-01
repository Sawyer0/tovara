"""Resource-ID-only extraction from untrusted webhook hint payloads."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

from tovara_core.storage import OutboxJobKind

_SHOPIFY_DIRECT_KEYS: tuple[tuple[str, str, str], ...] = (
    ("order_id", "Order", "order"),
    ("product_id", "Product", "product"),
    ("refund_id", "Refund", "refund"),
    ("fulfillment_id", "Fulfillment", "fulfillment"),
)
_SHOPIFY_TOPIC_RESOURCES: dict[str, str] = {
    "orders": "order",
    "order": "order",
    "products": "product",
    "product": "product",
    "refunds": "refund",
    "refund": "refund",
    "fulfillments": "fulfillment",
    "fulfillment": "fulfillment",
}
_SHOPIFY_RESOURCE_TYPES: dict[str, tuple[str, str]] = {
    "order": ("Order", "order_id"),
    "product": ("Product", "product_id"),
    "refund": ("Refund", "refund_id"),
    "fulfillment": ("Fulfillment", "fulfillment_id"),
}


@dataclass(frozen=True)
class WebhookJobSpec:
    """One outbox job derived strictly from an untrusted webhook resource ID."""

    kind: OutboxJobKind
    payload: dict[str, Any]
    dedupe_key: str


def _mapping(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    return None


def _identifier(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (str, int)):
        text = str(value).strip()
        return text if text else None
    return None


def _normalize_shopify_gid(value: Any, type_name: str) -> str | None:
    raw = _identifier(value)
    if raw is None:
        return None
    if raw.startswith("gid://shopify/"):
        return raw
    if raw.isdigit():
        return f"gid://shopify/{type_name}/{raw}"
    return raw


def _resource_from_topic(topic: str | None) -> str | None:
    if not topic:
        return None
    head = topic.split("/", 1)[0].strip().lower()
    return _SHOPIFY_TOPIC_RESOURCES.get(head)


def _resource_from_gid(value: Any) -> str | None:
    raw = _identifier(value)
    if raw is None or not raw.startswith("gid://shopify/"):
        return None
    parts = raw.split("/")
    return _SHOPIFY_TOPIC_RESOURCES.get(parts[-2].lower()) if len(parts) >= 2 else None


def _shopify_job(topic: str | None, resource: str, normalized: str) -> WebhookJobSpec:
    _type_name, resource_key = _SHOPIFY_RESOURCE_TYPES[resource]
    payload: dict[str, Any] = {"source": "shopify", resource_key: normalized}
    if topic is not None:
        payload["topic"] = topic
    return WebhookJobSpec(
        kind="shopify_fetch_verify",
        payload=payload,
        dedupe_key=f"shopify_fetch:{resource}:{normalized}",
    )


def _extract_shopify_jobs(
    payload: dict[str, Any], topic_header: str | None
) -> list[WebhookJobSpec]:
    topic = _identifier(payload.get("topic")) or _identifier(topic_header)
    topic_head = topic.split("/", 1)[0].lower() if topic else ""
    if topic_head in {"refund", "refunds", "fulfillment", "fulfillments"}:
        parent_order = _normalize_shopify_gid(payload.get("order_id"), "Order")
        if parent_order is not None:
            return [_shopify_job(topic, "order", parent_order)]
    jobs: list[WebhookJobSpec] = []
    for body_key, type_name, resource in _SHOPIFY_DIRECT_KEYS:
        if body_key not in payload:
            continue
        normalized = _normalize_shopify_gid(payload.get(body_key), type_name)
        if normalized is not None:
            jobs.append(_shopify_job(topic, resource, normalized))
    if jobs:
        return jobs
    fallback_value = payload.get("admin_graphql_api_id")
    if fallback_value is None:
        fallback_value = payload.get("id")
    if fallback_value is None:
        return []
    resource = _resource_from_gid(fallback_value) or _resource_from_topic(topic)
    if resource is None:
        return []
    type_name, _resource_key = _SHOPIFY_RESOURCE_TYPES[resource]
    normalized = _normalize_shopify_gid(fallback_value, type_name)
    return [] if normalized is None else [_shopify_job(topic, resource, normalized)]


def _record_meta_found(found: list[tuple[str, str]], kind: str, value: Any) -> None:
    identifier = _identifier(value)
    if identifier is not None and (kind, identifier) not in found:
        found.append((kind, identifier))


def _meta_change_identifiers(change: dict[str, Any]) -> list[tuple[str, Any]]:
    field_name = (_identifier(change.get("field")) or "").lower()
    value = _mapping(change.get("value"))
    if value is None:
        return []
    if field_name in {"comments", "comment"}:
        return [("comment", value.get("id"))]
    if field_name in {"messages", "message"}:
        message = _mapping(value.get("message"))
        if (message is not None and message.get("is_echo") is True) or value.get("is_echo") is True:
            return []
        mid = message.get("mid") if message is not None else None
        return [("message", mid or value.get("message_id") or value.get("mid"))]
    return []


def _meta_entry_identifiers(entry: dict[str, Any]) -> list[tuple[str, Any]]:
    identifiers: list[tuple[str, Any]] = []
    raw_changes = entry.get("changes")
    if isinstance(raw_changes, list):
        for raw_change in cast(list[Any], raw_changes):
            change = _mapping(raw_change)
            if change is not None:
                identifiers.extend(_meta_change_identifiers(change))
    raw_messages = entry.get("messaging")
    if isinstance(raw_messages, list):
        for raw_message in cast(list[Any], raw_messages):
            event = _mapping(raw_message)
            message = _mapping(event.get("message")) if event is not None else None
            if message is not None and message.get("is_echo") is not True:
                identifiers.append(("message", message.get("mid")))
    return identifiers


def _meta_entries(payload: dict[str, Any]) -> list[Any]:
    entries: list[Any] = []
    raw_entries = payload.get("entry")
    if isinstance(raw_entries, list):
        entries.extend(cast(list[Any], raw_entries))
    instagram = _mapping(payload.get("instagram"))
    if instagram is not None:
        nested_entries = instagram.get("entry")
        if isinstance(nested_entries, list):
            entries.extend(cast(list[Any], nested_entries))
    return entries


def _extract_meta_jobs(payload: dict[str, Any]) -> list[WebhookJobSpec]:
    found: list[tuple[str, str]] = []
    _record_meta_found(found, "comment", payload.get("comment_id"))
    _record_meta_found(found, "message", payload.get("message_id"))
    _record_meta_found(found, "message", payload.get("mid"))
    for raw_entry in _meta_entries(payload):
        entry = _mapping(raw_entry)
        if entry is None:
            continue
        for kind, value in _meta_entry_identifiers(entry):
            _record_meta_found(found, kind, value)
    return [
        WebhookJobSpec(
            kind="meta_fetch_verify",
            payload={"source": "meta", f"{kind}_id": identifier},
            dedupe_key=f"meta_fetch:{kind}:{identifier}",
        )
        for kind, identifier in found
    ]


def _extract_stripe_jobs(payload: dict[str, Any]) -> list[WebhookJobSpec]:
    session_id = _identifier(payload.get("checkout_session_id"))
    if session_id is None:
        data = _mapping(payload.get("data"))
        obj = _mapping(data.get("object")) if data is not None else None
        if obj is not None:
            candidate = _identifier(obj.get("id"))
            if candidate is not None and (
                obj.get("object") == "checkout.session" or candidate.startswith("cs_")
            ):
                session_id = candidate
    if session_id is None:
        candidate = _identifier(payload.get("id"))
        if candidate is not None and candidate.startswith("cs_"):
            session_id = candidate
    if session_id is None:
        return []
    return [
        WebhookJobSpec(
            kind="stripe_fetch_verify",
            payload={"source": "stripe", "checkout_session_id": session_id},
            dedupe_key=f"stripe_fetch:{session_id}",
        )
    ]


def build_job_specs(
    source: str, payload: dict[str, Any], topic_header: str | None
) -> list[WebhookJobSpec]:
    """Map an untrusted hint payload to outbox jobs containing only resource IDs."""
    if source == "shopify":
        return _extract_shopify_jobs(payload, topic_header)
    if source == "meta":
        return _extract_meta_jobs(payload)
    if source == "stripe":
        return _extract_stripe_jobs(payload)
    if source == "cron":
        return [
            WebhookJobSpec(
                kind="weekly_xray",
                payload={"source": "cron", "trigger": "weekly_xray"},
                dedupe_key="weekly_xray",
            )
        ]
    return []
