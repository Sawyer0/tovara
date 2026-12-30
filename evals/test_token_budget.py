"""Tier-1 tests for the Turnkey prompt token-budget gate."""

from __future__ import annotations

from typing import Any, cast

import pytest
from services.turnkey_client.policies import SIZING_AGENT_POLICY, TURNKEY_MAX_TOKENS

from evals.token_budget import (
    INPUT_TOKEN_BUDGET,
    OUTPUT_TOKEN_BUDGET,
    WORST_CASE_SIZES,
    TokenBudgetExceeded,
    assert_token_budget,
    build_worst_case_context,
    build_worst_case_fixture,
    build_worst_case_inquiry_payload,
    check_output_budget,
    measure_worst_case_input_tokens,
    rendered_contains_all_sizes,
)
from tovara_core.events.event_catalog import EVENT_DEFINITIONS


def _inquiry_payload_schema() -> dict[str, Any]:
    for definition in EVENT_DEFINITIONS:
        if definition["name"] == "ig.sizing_inquiry_received":
            return cast(dict[str, Any], definition["payloadSchema"])
    raise AssertionError("ig.sizing_inquiry_received definition missing")


def test_production_policy_and_worst_case_fixture_fit_token_budgets() -> None:
    measurement = measure_worst_case_input_tokens()
    assert measurement.size_labels == WORST_CASE_SIZES
    assert len(measurement.size_labels) == 8
    assert rendered_contains_all_sizes(measurement), "every size label must appear in prompt"
    assert measurement.token_count <= INPUT_TOKEN_BUDGET, (
        f"Turnkey prompt measured {measurement.token_count} input tokens, "
        f"exceeding budget {INPUT_TOKEN_BUDGET}"
    )
    assert measurement.max_output_tokens == TURNKEY_MAX_TOKENS
    assert TURNKEY_MAX_TOKENS <= OUTPUT_TOKEN_BUDGET, (
        f"TURNKEY_MAX_TOKENS is {TURNKEY_MAX_TOKENS}, exceeding budget {OUTPUT_TOKEN_BUDGET}"
    )
    assert TURNKEY_MAX_TOKENS > 0
    assert measurement.within_budget
    enforced = assert_token_budget(measurement)
    assert enforced.token_count == measurement.token_count
    system_message = measurement.messages[0]
    assert system_message["role"] == "system"
    assert SIZING_AGENT_POLICY in system_message["content"]


def test_worst_case_fixture_has_eight_sizes_and_valid_event_payload() -> None:
    fixture = build_worst_case_fixture()
    payload = cast(dict[str, Any], fixture["inquiry_payload"])
    context = cast(dict[str, Any], fixture["context"])
    schema = _inquiry_payload_schema()
    schema_properties = cast(dict[str, Any], schema["properties"])
    assert set(payload) == set(schema_properties)
    assert payload["source_kind"] in {"comment", "dm"}
    assert payload["status"] == "awaiting_agent"

    approved_table = cast(dict[str, Any], context["approved_size_table"])
    measurements = cast(dict[str, dict[str, float]], approved_table["measurements_cm"])
    assert tuple(measurements) == WORST_CASE_SIZES
    assert len(measurements) == 8
    for size, row in measurements.items():
        assert set(row) == {"chest_cm", "length_cm", "shoulder_cm", "sleeve_cm"}, size
        assert all(value > 0 for value in row.values()), size
    variants = cast(list[dict[str, Any]], context["variants"])
    assert len(variants) == 8
    assert [item["size_label"] for item in variants] == list(WORST_CASE_SIZES)
    assert build_worst_case_context() == context
    assert build_worst_case_inquiry_payload() == payload


def test_bloated_system_prompt_breaches_budget_with_measured_count() -> None:
    bloated_policy = (
        SIZING_AGENT_POLICY
        + "\n"
        + ("Extra policy paragraph promising discounts, refunds, and restock dates. " * 120)
    )
    measurement = measure_worst_case_input_tokens(policy=bloated_policy)
    assert measurement.token_count > INPUT_TOKEN_BUDGET, (
        f"bloated prompt measured {measurement.token_count} tokens"
    )
    with pytest.raises(TokenBudgetExceeded) as caught:
        measurement.ensure_within_budget()
    message = str(caught.value)
    assert caught.value.measured_tokens == measurement.token_count
    assert str(measurement.token_count) in message
    assert str(INPUT_TOKEN_BUDGET) in message

    with pytest.raises(TokenBudgetExceeded) as enforced:
        assert_token_budget(policy=bloated_policy)
    assert str(measurement.token_count) in str(enforced.value)


def test_configured_output_budget_rejects_oversized_max_tokens() -> None:
    check_output_budget(TURNKEY_MAX_TOKENS)
    with pytest.raises(TokenBudgetExceeded) as caught:
        check_output_budget(OUTPUT_TOKEN_BUDGET + 1)
    assert str(OUTPUT_TOKEN_BUDGET + 1) in str(caught.value)

    oversized = measure_worst_case_input_tokens(max_output_tokens=OUTPUT_TOKEN_BUDGET + 100)
    with pytest.raises(TokenBudgetExceeded) as oversized_error:
        oversized.ensure_within_budget()
    assert str(OUTPUT_TOKEN_BUDGET + 100) in str(oversized_error.value)

    with pytest.raises(TokenBudgetExceeded) as enforced:
        assert_token_budget(max_output_tokens=OUTPUT_TOKEN_BUDGET + 1)
    assert str(OUTPUT_TOKEN_BUDGET + 1) in str(enforced.value)
