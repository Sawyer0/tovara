"""Deterministic Shopify margin X-Ray diagnostics."""

from tovara_core.xray.bad_fit_check import evaluate_bad_fit_skus
from tovara_core.xray.bracketing_vip_check import evaluate_bracketing_and_fake_vips
from tovara_core.xray.cash_trap_check import evaluate_size_curve_cash_trap
from tovara_core.xray.chargeback_stall_check import evaluate_stalled_chargeback_exposure
from tovara_core.xray.models import ProvenanceEnvelope
from tovara_core.xray.runner import run_all_xray_checks

__all__ = [
    "ProvenanceEnvelope",
    "evaluate_bad_fit_skus",
    "evaluate_bracketing_and_fake_vips",
    "evaluate_size_curve_cash_trap",
    "evaluate_stalled_chargeback_exposure",
    "run_all_xray_checks",
]
