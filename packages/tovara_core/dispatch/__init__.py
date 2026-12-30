"""Deterministic inquiry filtering, coalescing, policy gating, and attribution."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Literal, cast

from pydantic import BaseModel, ConfigDict

from tovara_core.clock import Clock
from tovara_core.storage import (
    IgInquiryRecord,
    ShopifyRepository,
    ShopifyVariantRecord,
    SizingInquiryRepository,
    StoreConfigRecord,
)

if TYPE_CHECKING:
    from tovara_core.dispatch.attribution import reconcile_order_attribution
    from tovara_core.dispatch.coalescer import (
        flush_debouncing_inquiry,
        ingest_or_coalesce_inquiry,
    )
    from tovara_core.dispatch.noise_filter import classify_stage1_noise
    from tovara_core.dispatch.policy_gate import (
        finalize_reply_dispatch,
        validate_and_claim_sizing_reply,
    )

_PROMO_PATTERN = re.compile(
    r"\b(?:discount\w*|promo\w*|coupon\w*|use\s+code|refund\w*|cancel\w*|"
    r"money\s+back|chargeback\w*)\b|%\s*off\b",
    re.IGNORECASE,
)
_MEASUREMENT_TOLERANCE_CM = 0.2
_FLOAT_TOLERANCE = 1e-9


class PolicyRejectionError(Exception):
    """Raised when a deterministic policy gate rejects an outbound reply."""

    code: str
    message: str

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class ClaimedReplyPlan(BaseModel):
    """Validated reply plan persisted on an atomically claimed inquiry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    inquiry_id: str
    idempotency_key: str
    recommended_size: str
    variant_id: str
    reply_text: str
    cart_permalink: str
    attribution_token: str
    session_epoch: int
    source_kind: Literal["comment", "dm"]
    sender_reply_target_id: str | None
    ig_media_id: str | None
    idempotent_replay: bool = False


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def plan_from_record(record: IgInquiryRecord, *, idempotent_replay: bool) -> ClaimedReplyPlan:
    inquiry_key = record.idempotency_key
    recommended = record.recommended_size
    variant = record.variant_id
    reply = record.reply_text
    permalink = record.cart_permalink
    token = record.attribution_token
    if (
        inquiry_key is None
        or recommended is None
        or variant is None
        or reply is None
        or permalink is None
        or token is None
    ):
        raise PolicyRejectionError(
            "INCOMPLETE_DISPATCH_ROW", "inquiry row lacks claimed dispatch fields"
        )
    return ClaimedReplyPlan(
        inquiry_id=record.inquiry_id,
        idempotency_key=inquiry_key,
        recommended_size=recommended,
        variant_id=variant,
        reply_text=reply,
        cart_permalink=permalink,
        attribution_token=token,
        session_epoch=record.session_epoch,
        source_kind=record.source_kind,
        sender_reply_target_id=record.sender_reply_target_id,
        ig_media_id=record.ig_media_id,
        idempotent_replay=idempotent_replay,
    )


def check_store_gates(store: StoreConfigRecord) -> None:
    if store.outbound_paused == 1:
        raise PolicyRejectionError("OUTBOUND_PAUSED", "outbound replies are paused")
    if (
        store.plan_tier == "free_byo_ai"
        and store.replies_used_this_period >= store.monthly_reply_cap
    ):
        raise PolicyRejectionError("MONTHLY_CAP_REACHED", "monthly reply cap reached")


def check_inquiry_gates(
    store: StoreConfigRecord, inquiry: IgInquiryRecord, session_epoch: int | None
) -> None:
    if inquiry.status != "awaiting_agent":
        raise PolicyRejectionError("INVALID_INQUIRY_STATUS", f"status is {inquiry.status!r}")
    expected_epoch = store.session_epoch if session_epoch is None else session_epoch
    if inquiry.session_epoch != store.session_epoch or inquiry.session_epoch != expected_epoch:
        raise PolicyRejectionError("SESSION_EPOCH_MISMATCH", "inquiry session_epoch mismatch")


def check_reply_content(reply_text: str, inquiry: IgInquiryRecord, clock: Clock) -> None:
    if len(reply_text) > 900:
        raise PolicyRejectionError("REPLY_TOO_LONG", "reply_text exceeds 900 characters")
    if _PROMO_PATTERN.search(reply_text):
        raise PolicyRejectionError("PROMO_OR_POLICY_PROMISE", "reply promises promo or policy")
    age = clock.now_utc() - _parse_utc(inquiry.first_received_at_utc)
    max_age = timedelta(days=7) if inquiry.source_kind == "comment" else timedelta(hours=24)
    if age >= max_age:
        raise PolicyRejectionError("REPLY_WINDOW_EXPIRED", "reply window has expired")


def check_grounding(
    inquiries: SizingInquiryRepository,
    inquiry: IgInquiryRecord,
    recommended_size: str,
    cited_measurements_cm: Mapping[str, float],
) -> None:
    if not inquiry.product_id:
        raise PolicyRejectionError("NO_APPROVED_SIZE_TABLE", "inquiry has no product_id")
    table = inquiries.get_approved_size_table_for_product(inquiry.product_id)
    if table is None:
        raise PolicyRejectionError("NO_APPROVED_SIZE_TABLE", "no approved size table for product")
    try:
        decoded: object = json.loads(table.measurements_json)
    except json.JSONDecodeError as error:
        raise PolicyRejectionError("INVALID_SIZE_TABLE", "measurements_json is invalid") from error
    if not isinstance(decoded, dict):
        raise PolicyRejectionError("INVALID_SIZE_TABLE", "measurements_json must be an object")
    measurements = cast(dict[str, object], decoded)
    approved_value = measurements.get(recommended_size)
    if not isinstance(approved_value, dict):
        raise PolicyRejectionError("UNKNOWN_SIZE", f"size {recommended_size!r} is not approved")
    approved_row = cast(dict[str, object], approved_value)
    for key, cited in cited_measurements_cm.items():
        stored = approved_row.get(key)
        if not isinstance(stored, (int, float)) or isinstance(stored, bool):
            raise PolicyRejectionError(
                "UNGROUNDED_MEASUREMENT", f"measurement {key!r} is not in the approved table"
            )
        try:
            cited_value = float(cited)
        except (TypeError, ValueError) as error:
            raise PolicyRejectionError(
                "UNGROUNDED_MEASUREMENT", f"measurement {key!r} is not numeric"
            ) from error
        if abs(cited_value - float(stored)) > _MEASUREMENT_TOLERANCE_CM + _FLOAT_TOLERANCE:
            raise PolicyRejectionError(
                "UNGROUNDED_MEASUREMENT", f"measurement {key!r} deviates from approved value"
            )


def check_variant(
    conn: sqlite3.Connection, inquiry: IgInquiryRecord, variant_id: str
) -> ShopifyVariantRecord:
    variant = ShopifyRepository(conn).get_variant(variant_id)
    if variant is None:
        raise PolicyRejectionError("VARIANT_NOT_FOUND", f"variant {variant_id} not found")
    if variant.product_id != inquiry.product_id:
        raise PolicyRejectionError("VARIANT_PRODUCT_MISMATCH", "variant product mismatch")
    if variant.available_qty <= 0:
        raise PolicyRejectionError("OUT_OF_STOCK", "variant is out of stock")
    return variant


def __getattr__(name: str) -> object:
    if name == "reconcile_order_attribution":
        from tovara_core.dispatch.attribution import reconcile_order_attribution

        return reconcile_order_attribution
    if name in {"flush_debouncing_inquiry", "ingest_or_coalesce_inquiry"}:
        from tovara_core.dispatch import coalescer

        return getattr(coalescer, name)
    if name == "classify_stage1_noise":
        from tovara_core.dispatch.noise_filter import classify_stage1_noise

        return classify_stage1_noise
    if name in {"finalize_reply_dispatch", "validate_and_claim_sizing_reply"}:
        from tovara_core.dispatch import policy_gate

        return getattr(policy_gate, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "ClaimedReplyPlan",
    "PolicyRejectionError",
    "classify_stage1_noise",
    "finalize_reply_dispatch",
    "flush_debouncing_inquiry",
    "ingest_or_coalesce_inquiry",
    "reconcile_order_attribution",
    "validate_and_claim_sizing_reply",
]
