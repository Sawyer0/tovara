"""Synchronous workflow functions for /connect and /actions token routes."""

from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass
from typing import Any

from services.mcp_api.auth import hash_capability_token
from tovara_core.actions import (
    ActionTokenActionType,
    ActionTokenRecord,
    ActionTokenService,
    UnsupportedActionTypeError,
)
from tovara_core.clock import Clock
from tovara_core.facade_dispatch import pause_outbound
from tovara_core.settings import TovaraSettings, validate_public_https_url
from tovara_core.sizing import SizingTableService
from tovara_core.storage import (
    EventsOutboxRepository,
    OutboxJobRecord,
    SkuSizeTableRecord,
    StoreConfigRecord,
    StoreConfigRepository,
    immediate_transaction,
)

_RESUME_TARGETS: frozenset[str] = frozenset({"resume", "false", "0"})
SANDBOX_COMMENT_TEXT = (
    "What size should I get? I'm 5'11 and 180 lbs, which size fits the boxy hoodie?"
)


@dataclass(frozen=True)
class RedeemedAction:
    action_type: ActionTokenActionType
    approved_table: SkuSizeTableRecord | None = None
    store: StoreConfigRecord | None = None


def load_store(conn: sqlite3.Connection) -> StoreConfigRecord:
    return StoreConfigRepository(conn).get()


def rotate_mcp_bearer(conn: sqlite3.Connection, clock: Clock) -> str:
    raw_token = f"mcp_{secrets.token_urlsafe(32)}"
    StoreConfigRepository(conn).update_fields(
        {"mcp_bearer_token_hash": hash_capability_token(raw_token)}, clock
    )
    return raw_token


def claim_bootstrap_admin(
    conn: sqlite3.Connection, clock: Clock
) -> tuple[str, StoreConfigRecord] | None:
    raw_admin = secrets.token_urlsafe(32)
    claimed = StoreConfigRepository(conn).claim_bootstrap_admin(
        hash_capability_token(raw_admin), clock
    )
    if claimed is None:
        return None
    return raw_admin, claimed


def preview_action_token(
    conn: sqlite3.Connection, clock: Clock, token: str
) -> ActionTokenRecord | None:
    return ActionTokenService(conn, clock).preview_token(token)


def redeem_and_apply_action(conn: sqlite3.Connection, clock: Clock, token: str) -> RedeemedAction:
    with immediate_transaction(conn):
        record = ActionTokenService(conn, clock).redeem_token(token, "action_link")
        if record.action_type == "approve_size_table":
            approved = SizingTableService(conn, clock).approve_table(
                record.target_id, "action_link", True
            )
            return RedeemedAction("approve_size_table", approved_table=approved)
        elif record.action_type == "pause_outbound":
            paused = record.target_id.strip().lower() not in _RESUME_TARGETS
            updated_store = pause_outbound(conn, clock, paused, f"action_token:{record.target_id}")
            return RedeemedAction("pause_outbound", store=updated_store)
        elif record.action_type == "upgrade_turnkey":
            upgraded = StoreConfigRepository(conn).update_fields(
                {"plan_tier": "paid_turnkey"}, clock
            )
            EventsOutboxRepository(conn).append_audit_log(
                "action_link",
                "upgrade_turnkey",
                "upgraded",
                clock,
                target_id="store_config",
                metadata={"plan_tier": upgraded.plan_tier},
            )
            return RedeemedAction("upgrade_turnkey", store=upgraded)
        raise UnsupportedActionTypeError(f"unsupported action type: {record.action_type}")


def enqueue_meta_fetch_verify(
    conn: sqlite3.Connection, clock: Clock, comment_id: str
) -> OutboxJobRecord:
    return EventsOutboxRepository(conn).enqueue_outbox_job(
        "meta_fetch_verify",
        {"source": "meta", "comment_id": comment_id},
        clock,
        dedupe_key=f"meta_fetch:comment:{comment_id}",
    )


def build_checkout_payload(settings: TovaraSettings, plan: str, price_id: str) -> dict[str, Any]:
    base_url = validate_public_https_url(
        settings.public_base_url,
        app_env=settings.app_env,
        allow_query_fragment=False,
    ).rstrip("/")
    return {
        "mode": "subscription",
        "line_items": [{"price": price_id, "quantity": 1}],
        "client_reference_id": plan,
        "metadata": {"store_id": "1", "plan_tier": plan},
        "success_url": f"{base_url}/connect?upgrade=success",
        "cancel_url": f"{base_url}/connect?upgrade=cancel",
    }
