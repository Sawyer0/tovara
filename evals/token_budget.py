"""Deterministic token-budget gate for the Turnkey sizing agent prompt."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from services.turnkey_client.policies import TURNKEY_MAX_TOKENS, build_sizing_messages

INPUT_TOKEN_BUDGET = 1200
OUTPUT_TOKEN_BUDGET = 800
WORST_CASE_SIZES: tuple[str, ...] = ("XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL")
_MESSAGE_OVERHEAD_TOKENS = 4
_REPLY_PRIMING_TOKENS = 3


class TokenBudgetExceeded(RuntimeError):
    """Raised when measured prompt tokens exceed the enforced budget."""

    def __init__(self, *, measured_tokens: int, budget_tokens: int, dimension: str) -> None:
        self.measured_tokens = measured_tokens
        self.budget_tokens = budget_tokens
        self.dimension = dimension
        super().__init__(
            f"Turnkey {dimension} token budget exceeded: "
            f"measured {measured_tokens} tokens > budget {budget_tokens} tokens"
        )


def _encoding() -> Any:
    try:
        import tiktoken
    except ImportError as error:
        raise RuntimeError(
            "tiktoken is required for token budget evaluation; install dev dependencies"
        ) from error
    try:
        return tiktoken.get_encoding("cl100k_base")
    except Exception as error:
        raise RuntimeError(
            "tiktoken cl100k_base encoding is unavailable; ensure the encoding cache is present"
        ) from error


@dataclass(frozen=True)
class TokenMeasurement:
    """Measured prompt token counts and configured output budget."""

    token_count: int
    input_budget: int
    max_output_tokens: int
    output_budget: int
    messages: tuple[dict[str, str], ...]
    size_labels: tuple[str, ...]

    @property
    def within_budget(self) -> bool:
        return (
            self.token_count <= self.input_budget and self.max_output_tokens <= self.output_budget
        )

    def ensure_within_budget(self) -> None:
        if self.token_count > self.input_budget:
            raise TokenBudgetExceeded(
                measured_tokens=self.token_count,
                budget_tokens=self.input_budget,
                dimension="input",
            )
        if self.max_output_tokens > self.output_budget:
            raise TokenBudgetExceeded(
                measured_tokens=self.max_output_tokens,
                budget_tokens=self.output_budget,
                dimension="output",
            )


def build_worst_case_size_table() -> dict[str, dict[str, float]]:
    """Build an approved eight-size measurement table with four dimensions per size."""
    base_chest = 52.0
    base_length = 66.0
    base_shoulder = 43.0
    base_sleeve = 60.0
    table: dict[str, dict[str, float]] = {}
    for index, label in enumerate(WORST_CASE_SIZES):
        step = float(index)
        table[label] = {
            "chest_cm": round(base_chest + step * 4.0, 2),
            "length_cm": round(base_length + step * 2.0, 2),
            "shoulder_cm": round(base_shoulder + step * 1.25, 2),
            "sleeve_cm": round(base_sleeve + step * 1.5, 2),
        }
    return table


def build_worst_case_inquiry_payload() -> dict[str, Any]:
    """Build a worst-case ig.sizing_inquiry_received DM event payload."""
    return {
        "inquiry_id": "inq_worst_case_reference_8_sizes",
        "source_kind": "dm",
        "ig_media_id": "media_drop_reference_001",
        "product_id": "prod_boxy_hoodie_reference",
        "coalesced_text": (
            "Hi! I am 6 feet 2 inches, 210 pounds, chest 44 inches, waist 34 inches. "
            "I usually wear XL in tees but want a boxy fit for the heavyweight drop hoodie. "
            "Which size gives me enough chest room, shoulder width, and sleeve length, "
            "and is it in stock?"
        ),
        "sender_reply_target_id": "dm_thread_reference_001",
        "status": "awaiting_agent",
        "session_epoch": 1,
        "received_at_utc": "2026-12-30T12:00:00.000Z",
    }


def build_worst_case_context() -> dict[str, Any]:
    """Build the product context paired with the worst-case inquiry payload."""
    size_table = build_worst_case_size_table()
    variants = [
        {
            "variant_id": f"var_{label.lower()}",
            "size_label": label,
            "available_qty": 6 if label != "4XL" else 0,
            "in_stock": label != "4XL",
        }
        for label in WORST_CASE_SIZES
    ]
    return {
        "product_title": "Boxy Heavyweight Drop Hoodie",
        "approved_size_table": {
            "size_table_id": "st_reference_8_sizes",
            "version": 7,
            "fit_notes": (
                "Boxy relaxed fit with dropped shoulders. Garment measurements are flat-lay; "
                "size up for a layered hoodie fit."
            ),
            "measurements_cm": size_table,
        },
        "variants": variants,
    }


def build_worst_case_fixture() -> dict[str, Any]:
    """Return the complete worst-case event payload and product context fixture."""
    return {
        "inquiry_payload": build_worst_case_inquiry_payload(),
        "context": build_worst_case_context(),
    }


def render_reference_user_content(
    inquiry_payload: Mapping[str, Any], context: Mapping[str, Any]
) -> str:
    """Render the deterministic user prompt payload for token measurement."""
    envelope = {"inquiry": dict(inquiry_payload), "context": dict(context)}
    return json.dumps(envelope, sort_keys=True, ensure_ascii=False)


def build_reference_messages(
    policy: str,
    inquiry_payload: Mapping[str, Any],
    context: Mapping[str, Any],
) -> list[dict[str, str]]:
    """Build the two-message Turnkey prompt with policy plus inquiry context."""
    return [
        {"role": "system", "content": policy},
        {"role": "user", "content": render_reference_user_content(inquiry_payload, context)},
    ]


def _prompt_messages(
    *,
    policy: str | None,
    inquiry_payload: Mapping[str, Any],
    context: Mapping[str, Any],
) -> list[dict[str, str]]:
    if policy is None:
        return build_sizing_messages(inquiry_payload, context)
    return build_reference_messages(policy, inquiry_payload, context)


def measure_messages_tokens(messages: Sequence[Mapping[str, str]]) -> int:
    """Count cl100k_base tokens including chat message framing overhead."""
    encoding = _encoding()
    total = _REPLY_PRIMING_TOKENS
    for message in messages:
        role = str(message.get("role", ""))
        content = str(message.get("content", ""))
        total += _MESSAGE_OVERHEAD_TOKENS
        total += len(encoding.encode(role))
        total += len(encoding.encode(content))
    return total


def measure_worst_case_input_tokens(
    *,
    policy: str | None = None,
    inquiry_payload: Mapping[str, Any] | None = None,
    context: Mapping[str, Any] | None = None,
    max_output_tokens: int | None = None,
) -> TokenMeasurement:
    """Measure input tokens for the production policy plus worst-case fixture."""
    resolved_payload = (
        build_worst_case_inquiry_payload() if inquiry_payload is None else dict(inquiry_payload)
    )
    resolved_context = build_worst_case_context() if context is None else dict(context)
    resolved_max_output = TURNKEY_MAX_TOKENS if max_output_tokens is None else max_output_tokens
    messages = _prompt_messages(
        policy=policy, inquiry_payload=resolved_payload, context=resolved_context
    )
    token_count = measure_messages_tokens(messages)
    return TokenMeasurement(
        token_count=token_count,
        input_budget=INPUT_TOKEN_BUDGET,
        max_output_tokens=int(resolved_max_output),
        output_budget=OUTPUT_TOKEN_BUDGET,
        messages=tuple(messages),
        size_labels=WORST_CASE_SIZES,
    )


def check_output_budget(max_tokens: int) -> None:
    """Enforce the configured completion max_tokens budget."""
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    if max_tokens > OUTPUT_TOKEN_BUDGET:
        raise TokenBudgetExceeded(
            measured_tokens=max_tokens,
            budget_tokens=OUTPUT_TOKEN_BUDGET,
            dimension="output",
        )


def assert_token_budget(
    measurement: TokenMeasurement | None = None,
    *,
    policy: str | None = None,
    max_output_tokens: int | None = None,
) -> TokenMeasurement:
    """Assert the measured prompt and configured output budget fit policy limits."""
    if measurement is not None:
        measured = measurement
        if max_output_tokens is not None:
            measured = replace(measured, max_output_tokens=max_output_tokens)
    else:
        measured = measure_worst_case_input_tokens(
            policy=policy, max_output_tokens=max_output_tokens
        )
    measured.ensure_within_budget()
    check_output_budget(measured.max_output_tokens)
    return measured


def rendered_contains_all_sizes(measurement: TokenMeasurement) -> bool:
    """Return whether every reference size label appears in the rendered prompt."""
    combined = "\n".join(message["content"] for message in measurement.messages)
    return all(label in combined for label in WORST_CASE_SIZES)
