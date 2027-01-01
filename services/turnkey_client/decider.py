"""Bounded two-step Turnkey LLM sizing decider over the MCP core facade."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from tovara_core.dispatch import PolicyRejectionError
from tovara_core.facade import McpCoreFacade
from tovara_core.gateway import LlmGatewayAdapter

from .policies import (
    DEFAULT_LLM_MODEL,
    RECOVERABLE_REJECTION_CODES,
    TURNKEY_MAX_STEPS,
    TURNKEY_MAX_TOKENS,
    TURNKEY_TIMEOUT_SECONDS,
    DecisionParseError,
    build_sizing_messages,
    build_sizing_response_format,
    corrective_message,
    load_inquiry_context,
    parse_sizing_decision,
)


class SizingDecision(BaseModel):
    """Strict LLM JSON decision for one Instagram sizing inquiry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    recommended_size: str
    variant_id: str
    cited_measurements_cm: dict[str, float]
    reply_text: str
    action: Literal["reply", "escalate"]
    escalation_reason: str | None = None


class TurnkeyDecider:
    """Decide one inquiry with at most two bounded LLM Connector calls."""

    def __init__(
        self,
        facade: McpCoreFacade,
        llm_adapter: LlmGatewayAdapter,
        *,
        model: str = DEFAULT_LLM_MODEL,
    ) -> None:
        self._facade = facade
        self._llm = llm_adapter
        self._model = model

    async def handle_inquiry(self, inquiry_id: str) -> dict[str, Any]:
        """Ground, validate, and dispatch one sizing reply or escalate safely."""
        loaded = await asyncio.to_thread(load_inquiry_context, self._facade.conn, inquiry_id)
        if loaded is None:
            return {
                "outcome": "escalated",
                "llm_calls": 0,
                "inquiry_id": inquiry_id,
                "reason": "inquiry_not_found",
            }
        status, inquiry_payload, context_payload = loaded
        if status != "awaiting_agent":
            outcome = "replied" if status == "replied" else "escalated"
            return {
                "outcome": outcome,
                "llm_calls": 0,
                "inquiry_id": inquiry_id,
                "skipped": True,
                "reason": f"inquiry_status_{status}",
            }
        if context_payload["approved_size_table"] is None:
            return await self._escalate(
                inquiry_id=inquiry_id,
                reason="no_approved_size_table",
                summary="No approved size table is available for this inquiry.",
                llm_calls=0,
                steps=0,
            )
        messages = build_sizing_messages(inquiry_payload, context_payload)
        response_format = build_sizing_response_format()
        llm_calls = 0
        last_reason = "turnkey_decider_failed"
        last_summary = "Turnkey sizing agent could not produce an approved reply."
        for step in range(1, TURNKEY_MAX_STEPS + 1):
            llm_calls += 1
            decision, step_reason, step_summary = await self._request_decision(
                messages, response_format
            )
            if decision is None:
                last_reason, last_summary = step_reason, step_summary
                if step < TURNKEY_MAX_STEPS:
                    messages = [
                        *messages,
                        {"role": "user", "content": corrective_message(last_summary)},
                    ]
                    continue
                break
            if decision.action == "escalate":
                summary = (
                    decision.reply_text
                    or decision.escalation_reason
                    or ("Escalated by the Turnkey sizing agent.")
                )
                return await self._escalate(
                    inquiry_id=inquiry_id,
                    reason=decision.escalation_reason or "llm_requested_escalation",
                    summary=summary,
                    llm_calls=llm_calls,
                    steps=step,
                )
            kind, send_result, reason, summary = await self._attempt_send(inquiry_id, decision)
            completed = self._completed_result(
                kind, inquiry_id, decision, send_result, reason, step, llm_calls
            )
            if completed is not None:
                return completed
            if kind == "retry" and step < TURNKEY_MAX_STEPS:
                last_reason, last_summary = reason, summary
                messages = [
                    *messages,
                    {"role": "user", "content": corrective_message(summary)},
                ]
                continue
            last_reason, last_summary = reason, summary
            break
        return await self._escalate(
            inquiry_id=inquiry_id,
            reason=last_reason,
            summary=f"{last_summary} Escalated after bounded retry.",
            llm_calls=llm_calls,
            steps=llm_calls,
        )

    async def _request_decision(
        self,
        messages: list[dict[str, str]],
        response_format: dict[str, Any],
    ) -> tuple[SizingDecision | None, str, str]:
        try:
            response = await self._llm.chat_completion(
                model=self._model,
                messages=messages,
                max_tokens=TURNKEY_MAX_TOKENS,
                timeout_seconds=TURNKEY_TIMEOUT_SECONDS,
                response_format=response_format,
            )
        except Exception as error:
            return (
                None,
                f"llm_connector_error:{type(error).__name__}",
                "The Turnkey LLM connector failed.",
            )
        try:
            return parse_sizing_decision(response, SizingDecision.model_validate), "", ""
        except DecisionParseError as error:
            return (
                None,
                "invalid_llm_decision",
                f"LLM returned an invalid decision: {error}.",
            )

    async def _attempt_send(
        self, inquiry_id: str, decision: SizingDecision
    ) -> tuple[str, dict[str, Any] | None, str, str]:
        try:
            send_result = await self._facade.send_ig_sizing_reply(
                inquiry_id=inquiry_id,
                idempotency_key=f"turnkey:{inquiry_id}",
                recommended_size=decision.recommended_size,
                variant_id=decision.variant_id,
                cited_measurements_cm=decision.cited_measurements_cm,
                reply_text=decision.reply_text,
            )
        except PolicyRejectionError as error:
            if error.code == "HUMAN_AGENT_TAKEOVER":
                return "terminal", None, "gorgias_human_takeover", ""
            summary = f"Policy gate rejected the reply: {error.code} ({error.message})."
            kind = "retry" if error.code in RECOVERABLE_REJECTION_CODES else "failed"
            return kind, None, f"policy_rejected:{error.code}", summary
        outcome = send_result.get("outcome")
        if outcome in ("success", "idempotent_replay"):
            return "replied", send_result, "", ""
        if outcome in ("post_connect_5xx", "timeout", "client_4xx"):
            return "terminal", send_result, f"dispatch_{outcome}", ""
        return (
            "failed",
            send_result,
            f"dispatch_failed:{outcome}",
            "Reply dispatch did not complete and was escalated without retry.",
        )

    def _completed_result(
        self,
        kind: str,
        inquiry_id: str,
        decision: SizingDecision,
        send_result: dict[str, Any] | None,
        reason: str,
        step: int,
        llm_calls: int,
    ) -> dict[str, Any] | None:
        if kind == "replied":
            return {
                "outcome": "replied",
                "llm_calls": llm_calls,
                "inquiry_id": inquiry_id,
                "steps": step,
                "recommended_size": decision.recommended_size,
                "variant_id": decision.variant_id,
                "reply_text": decision.reply_text,
                "dispatch": send_result,
            }
        if kind == "terminal":
            return {
                "outcome": "escalated",
                "llm_calls": llm_calls,
                "inquiry_id": inquiry_id,
                "steps": step,
                "reason": reason,
                "dispatch": send_result,
            }
        return None

    async def _escalate(
        self,
        *,
        inquiry_id: str,
        reason: str,
        summary: str,
        llm_calls: int,
        steps: int,
    ) -> dict[str, Any]:
        escalation = await self._facade.escalate_ig_inquiry(
            inquiry_id=inquiry_id, reason=reason, summary=summary
        )
        return {
            "outcome": "escalated",
            "llm_calls": llm_calls,
            "inquiry_id": inquiry_id,
            "steps": steps,
            "reason": reason,
            "summary": summary,
            "escalation": escalation,
        }
