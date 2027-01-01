"""Zero-secret Gorgias ticket operations through the Sprites Gateway."""

from __future__ import annotations

import re
from typing import Any, cast
from urllib.parse import quote

from tovara_core.gateway.client import SpritesGatewayClient
from tovara_core.redaction import redact_text
from tovara_core.storage.models import IgInquiryRecord

_NON_SLUG_CHARS = re.compile(r"[^a-z0-9]+")
_TAKEOVER_TAGS = frozenset({"human-takeover", "agent-takeover"})
_BOT_MARKERS = frozenset({"tovara-bot", "tovara_bot"})


def _extract_tags(raw_tags: object) -> set[str]:
    tag_names: set[str] = set()
    if not isinstance(raw_tags, list):
        return tag_names
    for tag in cast(list[object], raw_tags):
        if isinstance(tag, str) and tag.strip():
            tag_names.add(tag.strip().lower())
        elif isinstance(tag, dict):
            name = cast(dict[str, Any], tag).get("name")
            if isinstance(name, str) and name.strip():
                tag_names.add(name.strip().lower())
    return tag_names


def _slugify(value: str) -> str:
    slug = _NON_SLUG_CHARS.sub("-", value.lower()).strip("-")
    return slug[:64] if slug else "other"


def _ticket_matches_inquiry(
    ticket: dict[str, Any], inquiry: IgInquiryRecord, tag_names: set[str]
) -> bool:
    target_ids = {
        value for value in (inquiry.sender_reply_target_id, inquiry.external_event_id) if value
    }
    thread_match = ticket.get("external_id") == f"tovara:{inquiry.inquiry_id}" or any(
        str(ticket.get(key, "")) in target_ids
        for key in ("external_id", "customer_id", "meta_id", "source_id")
    )
    return thread_match or f"tovara-inquiry:{inquiry.inquiry_id.lower()}" in tag_names


def _is_tovara_bot_message(message: dict[str, Any]) -> bool:
    if _extract_tags(message.get("tags")).intersection(_BOT_MARKERS):
        return True
    meta = message.get("meta")
    if isinstance(meta, dict):
        meta_map = cast(dict[str, Any], meta)
        if meta_map.get("tovara_bot") is True:
            return True
        source = meta_map.get("source")
        if isinstance(source, str) and source.strip().lower() in _BOT_MARKERS:
            return True
    sender = message.get("sender")
    if isinstance(sender, dict):
        sender_map = cast(dict[str, Any], sender)
        for key in ("name", "email", "id", "type"):
            raw = sender_map.get(key)
            if isinstance(raw, str) and raw.strip().lower() in _BOT_MARKERS:
                return True
    return False


def _ticket_has_human(ticket: dict[str, Any], tag_names: set[str]) -> bool:
    if ticket.get("assignee_user") or _TAKEOVER_TAGS.intersection(tag_names):
        return True
    messages = ticket.get("messages", [])
    if not isinstance(messages, list):
        return False
    return any(
        isinstance(message, dict)
        and cast(dict[str, Any], message).get("from_agent") is True
        and not _is_tovara_bot_message(cast(dict[str, Any], message))
        for message in cast(list[object], messages)
    )


def _is_open_status(raw_status: object) -> bool:
    return isinstance(raw_status, str) and raw_status.strip().lower() == "open"


class GorgiasGatewayAdapter:
    """Read takeover state and create idempotent escalation tickets."""

    def __init__(self, client: SpritesGatewayClient) -> None:
        self._client = client

    def is_configured(self) -> bool:
        """Return whether the optional Gorgias connector is bound."""
        return self._client.has_binding("gorgias")

    @staticmethod
    def _tickets(payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw: object = payload.get("data", payload.get("tickets", []))
        if isinstance(raw, dict):
            raw_mapping = cast(dict[str, Any], raw)
            raw = raw_mapping.get("data", raw_mapping.get("tickets", [raw_mapping]))
        if not isinstance(raw, list):
            return []
        return [
            cast(dict[str, Any], item) for item in cast(list[object], raw) if isinstance(item, dict)
        ]

    async def find_ticket_by_external_id(
        self, external_id: str, *, timeout_seconds: float | None = None
    ) -> dict[str, Any] | None:
        """Find one Gorgias ticket using its Tovara external ID."""
        path = f"api/tickets?external_id={quote(external_id, safe='')}"
        payload = await self._client.request_json(
            "gorgias", path, timeout_seconds=timeout_seconds or 10.0
        )
        for ticket in self._tickets(payload):
            if ticket.get("external_id") == external_id:
                return ticket
        return None

    async def list_open_tickets(
        self,
        external_id: str | None = None,
        *,
        timeout_seconds: float | None = None,
        retry_post_connect: bool = True,
    ) -> list[dict[str, Any]]:
        """List open tickets, optionally filtered to one external ID."""
        query = "status=open"
        if external_id is not None:
            query = f"status=open&external_id={quote(external_id, safe='')}"
        payload = await self._client.request_json(
            "gorgias",
            f"api/tickets?{query}",
            timeout_seconds=timeout_seconds or 10.0,
            retry_post_connect=retry_post_connect,
        )
        return [
            ticket for ticket in self._tickets(payload) if _is_open_status(ticket.get("status"))
        ]

    async def create_escalation_ticket(
        self,
        *,
        inquiry: IgInquiryRecord,
        reason: str,
        summary: str,
        shop_domain: str | None = None,
    ) -> dict[str, Any]:
        """Create a tagged ticket or reuse a prior ticket by external ID."""
        external_id = f"tovara:{inquiry.inquiry_id}"
        existing = await self.find_ticket_by_external_id(external_id)
        if existing is not None and existing.get("id") is not None:
            return {"ticket_id": str(existing["id"]), "reused": True}
        safe_reason = redact_text(reason)
        safe_summary = redact_text(summary)
        reason_slug = _slugify(safe_reason)
        tags = ["tovara", "tovara-escalation", f"tovara-reason:{reason_slug}"]
        tags.append(f"tovara-inquiry:{inquiry.inquiry_id}")
        if inquiry.product_id:
            tags.append(f"tovara-product:{inquiry.product_id}")
        channel = "instagram-direct-message" if inquiry.source_kind == "dm" else "instagram-comment"
        context = [
            f"Inquiry: {inquiry.inquiry_id}",
            f"Reason: {safe_reason}",
            f"Summary: {safe_summary}",
        ]
        if shop_domain:
            context.append(f"Shop: {shop_domain}")
        result = await self._client.request_json(
            "gorgias",
            "api/tickets",
            method="POST",
            retry_post_connect=False,
            json_body={
                "channel": channel,
                "via": "api",
                "status": "open",
                "external_id": external_id,
                "tags": [{"name": tag} for tag in tags],
                "subject": redact_text(f"Tovara IG escalation: {safe_reason}")[:200],
                "messages": [
                    {
                        "channel": channel,
                        "via": "api",
                        "from_agent": False,
                        "body_text": "\n".join(context),
                        "sender": {
                            "id": inquiry.sender_reply_target_id,
                            "name": f"ig:{inquiry.inquiry_id}",
                        },
                    }
                ],
            },
        )
        created: object = result.get("data", result)
        if not isinstance(created, dict):
            raise ValueError("Gorgias ticket response did not contain an ID")
        created_id: object = cast(dict[str, Any], created).get("id")
        if created_id is None:
            raise ValueError("Gorgias ticket response did not contain an ID")
        return {"ticket_id": str(created_id), "reused": False}

    def _find_human_ticket(
        self, tickets: list[dict[str, Any]], inquiry: IgInquiryRecord
    ) -> tuple[bool, str | None]:
        for ticket in tickets:
            tag_names = _extract_tags(ticket.get("tags"))
            ticket_id = str(ticket.get("id", "")) or None
            if _ticket_matches_inquiry(ticket, inquiry, tag_names) and _ticket_has_human(
                ticket, tag_names
            ):
                return True, ticket_id
        return False, None

    async def check_human_takeover(
        self, inquiry: IgInquiryRecord, *, timeout_seconds: float | None = None
    ) -> tuple[bool, str | None]:
        """Check open tickets for a human owner, reply, or takeover tag."""
        external_id = f"tovara:{inquiry.inquiry_id}"
        direct = await self.list_open_tickets(
            external_id,
            timeout_seconds=timeout_seconds,
            retry_post_connect=False,
        )
        found, ticket_id = self._find_human_ticket(direct, inquiry)
        if found:
            return True, ticket_id
        broad = await self.list_open_tickets(
            timeout_seconds=timeout_seconds,
            retry_post_connect=False,
        )
        return self._find_human_ticket(broad, inquiry)
