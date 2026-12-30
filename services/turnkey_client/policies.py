"""Turnkey sizing prompt policy, bounds, prompt builders, and completion parsing."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping
from typing import Any, cast

from pydantic import ValidationError

from tovara_core.storage import ShopifyRepository, SizingInquiryRepository

TURNKEY_MAX_STEPS: int = 2
TURNKEY_MAX_TOKENS: int = 800
TURNKEY_TIMEOUT_SECONDS: float = 10.0
DEFAULT_LLM_MODEL: str = "gpt-4o-mini"

RECOVERABLE_REJECTION_CODES: frozenset[str] = frozenset(
    {
        "UNGROUNDED_MEASUREMENT",
        "OUT_OF_STOCK",
        "VARIANT_OUT_OF_STOCK",
        "VARIANT_NOT_FOUND",
        "VARIANT_PRODUCT_MISMATCH",
        "UNKNOWN_SIZE",
        "REPLY_TOO_LONG",
        "PROMO_OR_POLICY_PROMISE",
    }
)

SIZING_AGENT_POLICY: str = (
    "You are Tovara's helpful fit assistant. Recommend one in-stock size in 1 to 3 short, "
    "friendly sentences using only the approved measurements_json and fit_notes provided, "
    "citing exact centimeter values when referenced; never invent discounts, restock dates, "
    "or internal tool names. If the message mentions a defect, refund, anger, or is too "
    "ambiguous to size confidently, set action to 'escalate' with a brief escalation_reason "
    "instead of replying."
)


def build_sizing_messages(
    inquiry_payload: Mapping[str, Any],
    context: Mapping[str, Any],
) -> list[dict[str, str]]:
    """Build system and user chat messages with self-contained inquiry/table JSON."""
    user_payload = {
        "inquiry": dict(inquiry_payload),
        "context": dict(context),
    }
    return [
        {"role": "system", "content": SIZING_AGENT_POLICY},
        {
            "role": "user",
            "content": json.dumps(user_payload, sort_keys=True, ensure_ascii=False),
        },
    ]


def build_sizing_response_format() -> dict[str, Any]:
    """Return the strict JSON-schema response_format for a sizing decision."""
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "tovara_sizing_decision",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "recommended_size",
                    "variant_id",
                    "cited_measurements_cm",
                    "reply_text",
                    "action",
                    "escalation_reason",
                ],
                "properties": {
                    "recommended_size": {"type": "string"},
                    "variant_id": {"type": "string"},
                    "cited_measurements_cm": {
                        "type": "object",
                        "additionalProperties": {"type": "number"},
                    },
                    "reply_text": {"type": "string"},
                    "action": {"type": "string", "enum": ["reply", "escalate"]},
                    "escalation_reason": {"type": ["string", "null"]},
                },
            },
        },
    }


class DecisionParseError(ValueError):
    """Raised when an LLM completion cannot be parsed into a decision model."""


def parse_sizing_decision[T](
    response: Mapping[str, Any],
    validate: Callable[[dict[str, Any]], T],
) -> T:
    """Parse fenced or raw JSON completion content with strict schema validation."""
    try:
        content = extract_completion_content(response)
    except ValueError as error:
        raise DecisionParseError(str(error)) from error
    cleaned = strip_code_fences(content)
    try:
        decoded: Any = json.loads(cleaned)
    except json.JSONDecodeError as error:
        raise DecisionParseError("decision is not valid JSON") from error
    if not isinstance(decoded, dict):
        raise DecisionParseError("decision must be a JSON object")
    try:
        return validate(cast(dict[str, Any], decoded))
    except ValidationError as error:
        raise DecisionParseError(f"decision schema invalid: {error.error_count()}") from error


def _parse_measurements(raw: str) -> dict[str, Any]:
    try:
        decoded: Any = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return cast(dict[str, Any], decoded) if isinstance(decoded, dict) else {}


def load_inquiry_context(
    conn: sqlite3.Connection, inquiry_id: str
) -> tuple[str, dict[str, Any], dict[str, Any]] | None:
    """Load inquiry, approved size table, and variant context via repositories."""
    inquiries = SizingInquiryRepository(conn)
    inquiry = inquiries.get_inquiry(inquiry_id)
    if inquiry is None:
        return None
    shopify = ShopifyRepository(conn)
    table = None
    variants: list[dict[str, Any]] = []
    product_title: str | None = None
    if inquiry.product_id is not None:
        table = inquiries.get_approved_size_table_for_product(inquiry.product_id)
        variants = [
            {
                "variant_id": item.variant_id,
                "size_label": item.size_label,
                "available_qty": item.available_qty,
                "in_stock": item.available_qty > 0,
            }
            for item in shopify.list_variants_for_product(inquiry.product_id)
        ]
        product = shopify.get_product(inquiry.product_id)
        if product is not None:
            product_title = product.title
    inquiry_payload: dict[str, Any] = {
        "inquiry_id": inquiry.inquiry_id,
        "source_kind": inquiry.source_kind,
        "product_id": inquiry.product_id,
        "ig_media_id": inquiry.ig_media_id,
        "text": inquiry.coalesced_text,
        "received_at_utc": inquiry.received_at_utc,
        "status": inquiry.status,
    }
    approved_table = None
    if table is not None:
        approved_table = {
            "size_table_id": table.size_table_id,
            "version": table.version,
            "fit_notes": table.fit_notes,
            "measurements_cm": _parse_measurements(table.measurements_json),
        }
    context: dict[str, Any] = {
        "product_title": product_title,
        "approved_size_table": approved_table,
        "variants": variants,
    }
    return inquiry.status, inquiry_payload, context


def extract_completion_content(response: Mapping[str, Any]) -> str:
    """Extract assistant text from an OpenAI-compatible completion payload."""
    choices = response.get("choices")
    if isinstance(choices, list) and choices:
        first = cast(object, choices[0])
        if isinstance(first, Mapping):
            first_map = cast(Mapping[str, Any], first)
            message = first_map.get("message")
            if isinstance(message, Mapping):
                content = cast(Mapping[str, Any], message).get("content")
                if isinstance(content, str):
                    return content
            text = first_map.get("text")
            if isinstance(text, str):
                return text
    direct = response.get("content")
    if isinstance(direct, str):
        return direct
    raise ValueError("completion payload has no text content")


def strip_code_fences(raw: str) -> str:
    """Remove one optional Markdown code fence around JSON content."""
    text = raw.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def corrective_message(rejection_summary: str) -> str:
    """Build a single corrective follow-up user message after a failed step."""
    return (
        f"{rejection_summary} Return a corrected JSON decision only. Use an in-stock "
        "variant_id and cite only exact approved measurements_cm for the recommended size "
        "from the approved size table, or set action to 'escalate' if a safe reply is not "
        "possible."
    )
