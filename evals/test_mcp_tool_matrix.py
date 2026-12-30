"""Tier-1 tests for frozen MCP contract locks and the policy-gate matrix."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, cast

from evals.mcp_tool_matrix import (
    MATRIX_MONTHLY_CAP,
    PLAN_TIERS,
    STORE_STATES,
    assert_tier_matrix,
    build_tier_matrix_cases,
    format_drift_report,
    load_contract_artifact,
    verify_contract_lock,
)

_EXPECTED_TOOLS = {
    "approve_drop_size_table",
    "escalate_ig_inquiry",
    "extract_product_size_table",
    "run_margin_xray",
    "send_ig_sizing_reply",
    "set_outbound_pause",
    "sync_shopify_store",
}
_EXPECTED_EVENTS = {
    "billing.cap_or_failover_triggered",
    "drop.product_detected",
    "ig.sizing_inquiry_received",
    "xray.alert_triggered",
}


async def test_frozen_contract_artifact_matches_live_fastmcp_server() -> None:
    contract = load_contract_artifact()
    assert set(cast(dict[str, Any], contract["tools"])) == _EXPECTED_TOOLS
    assert set(cast(dict[str, Any], contract["events"])) == _EXPECTED_EVENTS
    for name, definition in cast(dict[str, Any], contract["events"]).items():
        event = cast(dict[str, Any], definition)
        assert event["name"] == name
        assert "payloadSchema" in event
        assert "inputSchema" in event
    extensions = cast(dict[str, Any], contract["extensions"])
    events_extension = cast(dict[str, Any], extensions["io.modelcontextprotocol/events"])
    methods = cast(dict[str, Any], events_extension["methods"])
    assert set(methods) == {
        "events/list",
        "events/poll",
        "events/subscribe",
        "events/unsubscribe",
    }

    drifts = await verify_contract_lock()
    assert drifts == [], format_drift_report(drifts)


async def test_schema_drift_fails_with_structured_diff(tmp_path: Path) -> None:
    contract = copy.deepcopy(load_contract_artifact())
    tools = cast(dict[str, Any], contract["tools"])
    reply_tool = cast(dict[str, Any], tools["send_ig_sizing_reply"])
    input_schema = cast(dict[str, Any], reply_tool["input_schema"])
    properties = cast(dict[str, Any], input_schema["properties"])
    properties["renamed_inquiry_id"] = properties.pop("inquiry_id")

    extensions = cast(dict[str, Any], contract["extensions"])
    events_extension = cast(dict[str, Any], extensions["io.modelcontextprotocol/events"])
    methods = cast(dict[str, Any], events_extension["methods"])
    methods.pop("events/subscribe")

    drifted_path = tmp_path / "drifted-contract.json"
    drifted_path.write_text(json.dumps(contract), encoding="utf-8")

    drifts = await verify_contract_lock(drifted_path)
    report = format_drift_report(drifts)
    assert drifts
    assert "[missing] tools.send_ig_sizing_reply.input_schema.properties.renamed_inquiry_id" in (
        report
    )
    assert "[unexpected] tools.send_ig_sizing_reply.input_schema.properties.inquiry_id" in report
    assert "[unexpected] extensions.io.modelcontextprotocol/events.methods.events/subscribe" in (
        report
    )
    assert "expected=" in report
    assert "actual=" in report


def test_tier_matrix_cases_cover_all_nine_combinations() -> None:
    cases = build_tier_matrix_cases()
    assert len(cases) == 9
    assert len(PLAN_TIERS) == 3
    assert len(STORE_STATES) == 3
    observed = {(case.plan_tier, case.state) for case in cases}
    expected_pairs = {(tier, state) for tier in PLAN_TIERS for state in STORE_STATES}
    assert observed == expected_pairs
    outcomes = {(case.plan_tier, case.state): case.expected_outcome for case in cases}
    for tier in PLAN_TIERS:
        assert outcomes[(tier, "outbound_paused")] == "OUTBOUND_PAUSED"
        assert outcomes[(tier, "active")] == "claimed"
    assert outcomes[("free_byo_ai", "cap_reached")] == "PLAN_CAP_REACHED"
    assert outcomes[("paid_high_volume", "cap_reached")] == "claimed"
    assert outcomes[("paid_turnkey", "cap_reached")] == "claimed"


def test_tier_matrix_deterministic_policy_gate_outcomes(tmp_path: Path) -> None:
    results = assert_tier_matrix(tmp_path)
    assert len(results) == 9
    assert all(result.matched for result in results)
    by_pair = {(result.plan_tier, result.state): result for result in results}
    for tier in PLAN_TIERS:
        paused = by_pair[(tier, "outbound_paused")]
        assert paused.actual_outcome == "OUTBOUND_PAUSED"
        assert paused.inquiry_status == "awaiting_agent"
        assert paused.replies_used == 0

        active = by_pair[(tier, "active")]
        assert active.actual_outcome == "claimed"
        assert active.inquiry_status == "dispatching"
        assert active.replies_used == 1

    free_cap = by_pair[("free_byo_ai", "cap_reached")]
    assert free_cap.actual_outcome == "PLAN_CAP_REACHED"
    assert free_cap.inquiry_status == "awaiting_agent"
    assert free_cap.replies_used == MATRIX_MONTHLY_CAP

    for tier in ("paid_high_volume", "paid_turnkey"):
        paid_cap = by_pair[(tier, "cap_reached")]
        assert paid_cap.actual_outcome == "claimed"
        assert paid_cap.inquiry_status == "dispatching"
        assert paid_cap.replies_used == MATRIX_MONTHLY_CAP + 1
