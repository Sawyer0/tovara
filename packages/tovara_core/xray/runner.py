"""Run all deterministic Shopify margin X-Ray checks and persist findings."""

from __future__ import annotations

import sqlite3
from typing import Literal

from tovara_core.clock import Clock
from tovara_core.settings import TovaraSettings
from tovara_core.storage import EventsOutboxRepository
from tovara_core.xray.bad_fit_check import evaluate_bad_fit_skus
from tovara_core.xray.bracketing_vip_check import evaluate_bracketing_and_fake_vips
from tovara_core.xray.cash_trap_check import evaluate_size_curve_cash_trap
from tovara_core.xray.chargeback_stall_check import evaluate_stalled_chargeback_exposure
from tovara_core.xray.models import ProvenanceEnvelope

XRAY_WINDOW_DAYS = 60


def run_all_xray_checks(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
    trigger_kind: Literal["manual", "scheduled_cron"] = "manual",
) -> list[ProvenanceEnvelope]:
    """Execute all four X-Ray checks in deterministic order and persist one run."""
    envelopes = [
        evaluate_size_curve_cash_trap(conn, settings, clock),
        evaluate_bracketing_and_fake_vips(conn, settings, clock),
        evaluate_bad_fit_skus(conn, settings, clock),
        evaluate_stalled_chargeback_exposure(conn, settings, clock),
    ]
    EventsOutboxRepository(conn).insert_xray_run(
        trigger_kind=trigger_kind,
        window_days=XRAY_WINDOW_DAYS,
        window_clamped_60d=True,
        findings_json=[envelope.model_dump() for envelope in envelopes],
        clock=clock,
    )
    return envelopes
