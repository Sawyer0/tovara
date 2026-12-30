"""Persist authoritative Stripe checkout session verification into SQLite."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from typing import Any, Literal, cast

from tovara_core.clock import Clock
from tovara_core.storage import EventsOutboxRepository, StoreConfigRepository, immediate_transaction

_PLAN_TIERS = frozenset({"free_byo_ai", "paid_high_volume", "paid_turnkey"})
PlanTier = Literal["free_byo_ai", "paid_high_volume", "paid_turnkey"]


def _as_mapping(value: object) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        return cast(Mapping[str, Any], value)
    return None


def _lower_str(value: object) -> str:
    return value.strip().lower() if isinstance(value, str) else ""


def _valid_plan_tier(metadata: Mapping[str, Any] | None) -> PlanTier | None:
    if metadata is None:
        return None
    raw = metadata.get("plan_tier")
    if not isinstance(raw, str) or raw not in _PLAN_TIERS:
        return None
    return cast(PlanTier, raw)


def apply_stripe_checkout_session(
    conn: sqlite3.Connection,
    clock: Clock,
    session_id: str,
    session: Mapping[str, Any],
) -> str:
    """Update the plan tier and audit log from an outward Stripe fetch."""
    payment_status = _lower_str(session.get("payment_status"))
    status = _lower_str(session.get("status"))
    plan_tier = _valid_plan_tier(_as_mapping(session.get("metadata")))
    upgraded = plan_tier is not None and (payment_status == "paid" or status == "complete")
    outcome = "upgraded" if upgraded else "verified"
    events = EventsOutboxRepository(conn)
    with immediate_transaction(conn):
        if upgraded and plan_tier is not None:
            StoreConfigRepository(conn).update_fields({"plan_tier": plan_tier}, clock)
        events.append_audit_log(
            actor="system",
            action="stripe_fetch_verify",
            outcome=outcome,
            clock=clock,
            target_id=session_id,
            metadata={
                "payment_status": payment_status or None,
                "status": status or None,
                "plan_tier": plan_tier,
            },
        )
    return outcome
