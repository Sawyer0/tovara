"""Scheduled weekly X-Ray execution and alert payload derivation."""

from __future__ import annotations

import sqlite3
from typing import Any

from tovara_core.clock import Clock
from tovara_core.events.klaviyo_sync import enqueue_klaviyo_xray_jobs
from tovara_core.settings import TovaraSettings
from tovara_core.xray import run_all_xray_checks


def evaluate_weekly_xray(
    conn: sqlite3.Connection,
    settings: TovaraSettings,
    clock: Clock,
) -> list[dict[str, Any]]:
    """Run all X-Ray checks and return payloads for material verified leaks."""
    envelopes = run_all_xray_checks(
        conn,
        settings,
        clock,
        trigger_kind="scheduled_cron",
    )
    enqueue_klaviyo_xray_jobs(conn, settings, clock, envelopes)
    alerts: list[dict[str, Any]] = []
    for envelope in envelopes:
        leak_cents = envelope.estimated_leak_cents
        if envelope.confidence not in {"verified", "lower_bound"} or leak_cents is None:
            continue
        if leak_cents < settings.min_alert_leak_cents:
            continue
        alerts.append(
            {
                "check_id": envelope.check_id,
                "confidence": envelope.confidence,
                "estimated_leak_cents": leak_cents,
                "headline": envelope.headline,
                "evidence": envelope.evidence,
                "trigger_kind": "scheduled_cron",
                "window_days": 60,
            }
        )
    return alerts
