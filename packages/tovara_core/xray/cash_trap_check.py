"""Size-curve cash trap X-Ray check."""

from __future__ import annotations

import sqlite3
from typing import Any, Literal

from tovara_core.clock import Clock
from tovara_core.settings import TovaraSettings
from tovara_core.storage import ShopifyRepository, ShopifyVariantRecord
from tovara_core.xray.models import ProvenanceEnvelope, age_days

CHECK_ID = "size_curve_cash_trap"


def _variant_evidence(
    product_id: str, variant: ShopifyVariantRecord
) -> tuple[dict[str, Any], bool]:
    if variant.unit_cost_cents is None:
        used_fallback = True
        cost_basis = variant.price_cents
    else:
        used_fallback = False
        cost_basis = variant.unit_cost_cents
    trapped_cents = variant.available_qty * cost_basis
    record: dict[str, Any] = {
        "product_id": product_id,
        "variant_id": variant.variant_id,
        "numeric_variant_id": variant.numeric_variant_id,
        "size_label": variant.size_label,
        "available_qty": variant.available_qty,
        "unit_cost_cents": variant.unit_cost_cents,
        "price_cents": variant.price_cents,
        "used_retail_fallback": used_fallback,
        "trapped_cents": trapped_cents,
    }
    return record, used_fallback


def evaluate_size_curve_cash_trap(
    conn: sqlite3.Connection, settings: TovaraSettings, clock: Clock
) -> ProvenanceEnvelope:
    """Flag trapped capital in post-drop products with sold-out and overstocked sizes."""
    repo = ShopifyRepository(conn)
    now = clock.now_utc()
    evidence: list[dict[str, Any]] = []
    used_fallback = False
    for product in repo.list_products():
        published_at = product.published_at_utc
        if published_at is None:
            continue
        if age_days(published_at, now) <= settings.post_drop_age_days:
            continue
        variants = repo.list_variants_for_product(product.product_id)
        has_sold_out = any(variant.available_qty == 0 for variant in variants)
        positive_variants = [variant for variant in variants if variant.available_qty > 0]
        if not has_sold_out or not positive_variants:
            continue
        for variant in positive_variants:
            record, variant_fallback = _variant_evidence(product.product_id, variant)
            evidence.append(record)
            used_fallback = used_fallback or variant_fallback

    sample_size = len(evidence)
    if sample_size == 0:
        return ProvenanceEnvelope(
            check_id=CHECK_ID,
            confidence="insufficient_sample",
            data_basis_flags=[],
            sample_size=0,
            sample_floor=1,
            estimated_leak_cents=None,
            headline="No post-drop products with sold-out sizes and overstocked siblings",
            evidence=[],
        )

    evidence.sort(key=lambda entry: (str(entry["product_id"]), str(entry["variant_id"])))
    flags = ["retail_value_fallback"] if used_fallback else []
    confidence: Literal["verified", "lower_bound"] = "lower_bound" if used_fallback else "verified"
    trapped_cents = sum(int(entry["trapped_cents"]) for entry in evidence)
    return ProvenanceEnvelope(
        check_id=CHECK_ID,
        confidence=confidence,
        data_basis_flags=flags,
        sample_size=sample_size,
        sample_floor=1,
        estimated_leak_cents=trapped_cents,
        headline=f"{sample_size} overstocked variants trapped behind sold-out sizes",
        evidence=evidence,
    )
