"""X-Ray serialization and alert-threshold policy for the MCP facade."""

from __future__ import annotations

from typing import Any

from tovara_core.settings import TovaraSettings
from tovara_core.xray import ProvenanceEnvelope

_ALERTABLE_CONFIDENCES = frozenset({"verified", "lower_bound"})
_XRAY_WINDOW_DAYS = 60


def serialize_checks(envelopes: list[ProvenanceEnvelope]) -> list[dict[str, Any]]:
    """Serialize X-Ray provenance envelopes into plain dictionaries."""
    return [envelope.model_dump() for envelope in envelopes]


def build_xray_alert_payload(
    envelopes: list[ProvenanceEnvelope], settings: TovaraSettings
) -> dict[str, Any] | None:
    """Return an alert payload when at least one confident check breaches the threshold."""
    qualifying = [
        envelope
        for envelope in envelopes
        if envelope.confidence in _ALERTABLE_CONFIDENCES
        and envelope.estimated_leak_cents is not None
        and envelope.estimated_leak_cents >= settings.min_alert_leak_cents
    ]
    if not qualifying:
        return None
    leaks = [envelope.estimated_leak_cents or 0 for envelope in qualifying]
    primary = max(qualifying, key=lambda envelope: envelope.estimated_leak_cents or 0)
    return {
        "check_id": primary.check_id,
        "confidence": primary.confidence,
        "estimated_leak_cents": primary.estimated_leak_cents or 0,
        "headline": primary.headline,
        "evidence": list(primary.evidence),
        "trigger_kind": "manual",
        "window_days": _XRAY_WINDOW_DAYS,
        "threshold_cents": settings.min_alert_leak_cents,
        "total_estimated_leak_cents": sum(leaks),
        "findings": [envelope.model_dump() for envelope in qualifying],
        "query": {
            "lookback_days": _XRAY_WINDOW_DAYS,
            "min_alert_leak_cents": settings.min_alert_leak_cents,
        },
    }
