"""Deterministic canonical categories for external return reasons."""

from __future__ import annotations

import re
from typing import Literal

FitCategory = Literal[
    "too_small", "too_large", "poor_fit", "bracketing", "quality_defect", "style_other"
]
ReturnOutcome = Literal["refund", "exchange", "store_credit", "unknown"]

_TOO_SMALL_RE = re.compile(
    r"\b(?:too small|runs small|size up|sized up|too tight|tight|too short|runs short|narrow)\b"
)
_TOO_LARGE_RE = re.compile(
    r"\b(?:too large|too big|runs large|runs big|size down|sized down|"
    r"too loose|loose|baggy|oversized)\b"
)
_BRACKETING_RE = re.compile(
    r"\b(?:multiple sizes?|ordered multiple|bought multiple|bracket(?:ing|ed)?|two sizes)\b"
)
_DEFECT_RE = re.compile(
    r"\b(?:defect(?:ive)?|damaged|quality|broken|stitch(?:ing)?|wrong item|flaw(?:ed)?)\b"
)
_POOR_FIT_RE = re.compile(
    r"\b(?:didn'?t fit|does not fit|bad fit|poor fit|wrong size|sizing|uncomfortable|fit)\b"
)


def classify_return_reason(raw_reason: str) -> FitCategory:
    """Map a provider reason phrase to one stable fit or quality category."""
    reason = " ".join(raw_reason.casefold().replace("_", " ").replace("-", " ").split())
    if _BRACKETING_RE.search(reason):
        return "bracketing"
    if _TOO_SMALL_RE.search(reason):
        return "too_small"
    if _TOO_LARGE_RE.search(reason):
        return "too_large"
    if _DEFECT_RE.search(reason):
        return "quality_defect"
    if _POOR_FIT_RE.search(reason):
        return "poor_fit"
    return "style_other"


def normalize_return_outcome(raw_outcome: str | None) -> ReturnOutcome:
    """Normalize provider return disposition labels."""
    outcome = "" if raw_outcome is None else raw_outcome.casefold().replace("-", "_").strip()
    if "exchange" in outcome:
        return "exchange"
    if "credit" in outcome:
        return "store_credit"
    if "refund" in outcome or outcome in {"returned", "refunded"}:
        return "refund"
    return "unknown"
