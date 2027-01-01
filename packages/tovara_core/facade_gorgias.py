"""Fail-closed Gorgias human-takeover guard for IG reply dispatch."""

from __future__ import annotations

import asyncio
import sqlite3

from tovara_core.clock import Clock
from tovara_core.dispatch import PolicyRejectionError
from tovara_core.gateway.gorgias_adapter import GorgiasGatewayAdapter
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    EventsOutboxRepository,
    InquiryStateConflictError,
    SizingInquiryRepository,
    immediate_transaction,
)
from tovara_core.storage.models import IgInquiryRecord


def _load_takeover_inputs(
    conn: sqlite3.Connection, inquiry_id: str, idempotency_key: str
) -> tuple[IgInquiryRecord | None, IgInquiryRecord | None]:
    repository = SizingInquiryRepository(conn)
    replay = repository.get_inquiry_by_idempotency_key(idempotency_key)
    inquiry = repository.get_inquiry(inquiry_id)
    return replay, inquiry


def _persist_takeover(
    conn: sqlite3.Connection, inquiry_id: str, ticket_id: str | None, clock: Clock
) -> bool:
    with immediate_transaction(conn):
        try:
            SizingInquiryRepository(conn).compare_and_set_inquiry_status(
                inquiry_id,
                "awaiting_agent",
                "escalated",
                "gorgias_human_takeover",
            )
        except InquiryStateConflictError:
            return False
        EventsOutboxRepository(conn).append_audit_log(
            "system",
            "gorgias_human_takeover",
            "escalated",
            clock,
            target_id=inquiry_id,
            metadata={"gorgias_ticket_id": ticket_id},
        )
        return True


async def guard_gorgias_takeover(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    gorgias_adapter: GorgiasGatewayAdapter,
    *,
    inquiry_id: str,
    idempotency_key: str,
) -> None:
    """Reject reply dispatch before quota claim when a human owns the inquiry."""
    if not gorgias_adapter.is_configured():
        return
    replay, inquiry = await asyncio.to_thread(
        _load_takeover_inputs, conn, inquiry_id, idempotency_key
    )
    if replay is not None:
        if replay.inquiry_id != inquiry_id:
            raise PolicyRejectionError(
                "IDEMPOTENCY_CONFLICT", "idempotency_key belongs to another inquiry"
            )
        if replay.status in ("dispatching", "replied", "uncertain_escalated"):
            return
    if inquiry is None:
        raise PolicyRejectionError("INQUIRY_NOT_FOUND", f"inquiry {inquiry_id} not found")
    if inquiry.status != "awaiting_agent":
        return
    try:
        taken_over, ticket_id = await gorgias_adapter.check_human_takeover(
            inquiry, timeout_seconds=settings.gorgias_takeover_timeout_seconds
        )
    except Exception as error:
        raise PolicyRejectionError(
            "GORGIAS_TAKEOVER_CHECK_FAILED", "Gorgias takeover verification failed"
        ) from error
    if not taken_over:
        return
    await asyncio.to_thread(_persist_takeover, conn, inquiry_id, ticket_id, clock)
    raise PolicyRejectionError(
        "HUMAN_AGENT_TAKEOVER", "A human agent is handling this Instagram inquiry"
    )
