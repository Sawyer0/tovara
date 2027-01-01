"""End-to-end tests for the paid_turnkey autopilot client and bounded LLM loop."""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import shutil
import sqlite3
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from scripts.run_sprite_server import create_live_sprite_app
from services.mcp_api.auth import hash_capability_token
from services.turnkey_client import (
    DEFAULT_LLM_MODEL,
    SIZING_AGENT_POLICY,
    TURNKEY_MAX_TOKENS,
    TURNKEY_TIMEOUT_SECONDS,
    TurnkeyAutopilotSubscriber,
    TurnkeyDecider,
)

from tests.clock import ManualClock
from tests.test_architecture_rules import (
    find_async_db_violations_in_root,
    find_backend_line_violations,
    find_service_sql_violations,
)
from tests.test_source_hygiene import scan_hygiene
from tovara_core.actions import ActionTokenService
from tovara_core.dispatch import ingest_or_coalesce_inquiry
from tovara_core.events.outbox_actions import run_turnkey_dispatch
from tovara_core.events.sep3415_store import emit_event_sync
from tovara_core.facade import McpCoreFacade
from tovara_core.gateway import (
    LlmGatewayAdapter,
    ResendGatewayAdapter,
    SlackGatewayAdapter,
    SpritesGatewayClient,
)
from tovara_core.settings import TovaraSettings
from tovara_core.storage import (
    ShopifyProductRecord,
    ShopifyRepository,
    ShopifyVariantRecord,
    SizingInquiryRepository,
    SkuSizeTableRecord,
    StoreConfigRepository,
    initialize_schema,
    open_sqlite,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SERVICE_DIR = _REPO_ROOT / "services" / "turnkey_client"
_TEST_FILE = Path(__file__).resolve()
_CONNECTOR_IDS = {
    "shopify": "conn_shopify",
    "meta": "conn_meta",
    "slack": "conn_slack",
    "stripe": "conn_stripe",
    "resend": "conn_resend",
    "llm": "conn_llm",
}


class GatewayRecorder:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, json={"ok": True})


class RecordingFacade(McpCoreFacade):
    def __init__(
        self,
        conn: sqlite3.Connection,
        settings: TovaraSettings,
        clock: ManualClock,
        *,
        gateway_client: SpritesGatewayClient,
    ) -> None:
        super().__init__(conn, settings, clock, gateway_client=gateway_client)
        self.send_attempts: int = 0
        self.escalations: list[dict[str, str]] = []

    async def send_ig_sizing_reply(
        self,
        inquiry_id: str,
        idempotency_key: str,
        recommended_size: str,
        variant_id: str,
        cited_measurements_cm: Mapping[str, float],
        reply_text: str,
    ) -> dict[str, Any]:
        self.send_attempts += 1
        return await super().send_ig_sizing_reply(
            inquiry_id=inquiry_id,
            idempotency_key=idempotency_key,
            recommended_size=recommended_size,
            variant_id=variant_id,
            cited_measurements_cm=cited_measurements_cm,
            reply_text=reply_text,
        )

    async def escalate_ig_inquiry(
        self, inquiry_id: str, reason: str, summary: str
    ) -> dict[str, Any]:
        self.escalations.append({"inquiry_id": inquiry_id, "reason": reason, "summary": summary})
        return await super().escalate_ig_inquiry(
            inquiry_id=inquiry_id, reason=reason, summary=summary
        )


class FakeLlmAdapter:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    async def chat_completion(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        max_tokens: int = 800,
        timeout_seconds: float = 10.0,
        temperature: float | None = None,
        response_format: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "model": model,
                "messages": [dict(message) for message in messages],
                "max_tokens": max_tokens,
                "timeout_seconds": timeout_seconds,
                "temperature": temperature,
                "response_format": response_format,
            }
        )
        if not self.responses:
            raise RuntimeError("no scripted llm response")
        return self.responses.pop(0)


class FakeSlackAdapter:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.messages: list[dict[str, Any]] = []

    async def post_message(
        self,
        *,
        channel: str,
        text: str,
        blocks: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if self.fail:
            raise RuntimeError("slack failure /actions/act_secret_token")
        self.messages.append({"channel": channel, "text": text, "blocks": blocks})
        return {"ok": True}


class FakeResendAdapter:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.emails: list[dict[str, Any]] = []

    async def send_email(
        self,
        *,
        sender: str,
        recipients: Sequence[str],
        subject: str,
        html: str,
        text: str | None = None,
    ) -> dict[str, Any]:
        if self.fail:
            raise RuntimeError("email failure /actions/act_secret_token")
        self.emails.append(
            {
                "sender": sender,
                "recipients": list(recipients),
                "subject": subject,
                "html": html,
                "text": text,
            }
        )
        return {"id": "email_1"}


@dataclass
class TurnkeyEnv:
    conn: sqlite3.Connection
    clock: ManualClock
    settings: TovaraSettings
    facade: RecordingFacade
    recorder: GatewayRecorder


@pytest.fixture
async def env(tmp_path: Path) -> AsyncIterator[TurnkeyEnv]:
    clock = ManualClock()
    conn = open_sqlite(tmp_path / "tovara.sqlite")
    settings = TovaraSettings(
        data_dir=tmp_path,
        gateway_base_url="http://sprite.internal/v1/gateway",
        connector_ids=dict(_CONNECTOR_IDS),
        app_env="local",
    )
    initialize_schema(conn, clock, settings=settings)
    StoreConfigRepository(conn).update_fields(
        {
            "shop_domain": "shop.example.com",
            "ig_user_id": "ig_user_1",
            "plan_tier": "paid_turnkey",
            "monthly_reply_cap": 25,
            "replies_used_this_period": 0,
        },
        clock,
    )
    _seed_catalog(conn, clock)
    recorder = GatewayRecorder()
    gateway = SpritesGatewayClient(
        settings,
        clock=clock,
        transport=httpx.MockTransport(recorder.respond),
    )
    facade = RecordingFacade(conn, settings, clock, gateway_client=gateway)
    try:
        yield TurnkeyEnv(
            conn=conn, clock=clock, settings=settings, facade=facade, recorder=recorder
        )
    finally:
        await facade.aclose()
        await gateway.aclose()
        conn.close()


def _seed_catalog(conn: sqlite3.Connection, clock: ManualClock) -> None:
    synced = clock.now_iso()
    shopify = ShopifyRepository(conn)
    shopify.upsert_product(
        ShopifyProductRecord(
            product_id="prod_1",
            title="Boxy Hoodie",
            handle="boxy-hoodie",
            body_html="<p>Heavyweight hoodie</p>",
            product_type="hoodies",
            status="active",
            metafields_json="{}",
            published_at_utc=synced,
            synced_at_utc=synced,
        )
    )
    for variant_id, numeric_id, label, qty in (
        ("var_s", "101", "S", 5),
        ("var_m", "102", "M", 5),
        ("var_l", "103", "L", 5),
    ):
        shopify.upsert_variant(
            ShopifyVariantRecord(
                variant_id=variant_id,
                numeric_variant_id=numeric_id,
                product_id="prod_1",
                sku=f"HOOD-{label}",
                size_label=label,
                price_cents=4500,
                unit_cost_cents=None,
                available_qty=qty,
                synced_at_utc=synced,
            )
        )
    SizingInquiryRepository(conn).create_size_table(
        SkuSizeTableRecord(
            size_table_id="st_approved",
            product_id="prod_1",
            version=1,
            status="approved",
            source_kind="shopify_html",
            fit_notes="boxy fit; size up for an oversized look",
            measurements_json=json.dumps(
                {
                    "S": {"chest_cm": 55.0},
                    "M": {"chest_cm": 58.0},
                    "L": {"chest_cm": 60.96, "length_cm": 72.39},
                },
                sort_keys=True,
            ),
            ig_media_ids_json="[]",
            approved_by="founder",
            approved_at_utc=synced,
            created_at_utc=synced,
        )
    )


def _new_inquiry(env: TurnkeyEnv, external_event_id: str = "comment_1") -> str:
    record = ingest_or_coalesce_inquiry(
        env.conn,
        env.settings,
        env.clock,
        external_event_id=external_event_id,
        source_kind="comment",
        text="I am 5'10 170 lbs. Which size hoodie should I get?",
        ig_media_id="media_1",
        product_id="prod_1",
        sender_reply_target_id="c_reply_1",
    )
    assert record.status == "awaiting_agent"
    return record.inquiry_id


def _llm_response(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"content": content}}]}


def _decision_content(
    *,
    recommended_size: str = "L",
    variant_id: str = "var_l",
    cited: Mapping[str, float] | None = None,
    reply_text: str = "Size L fits best with a 60.96 cm chest measurement.",
    action: str = "reply",
    escalation_reason: str | None = None,
) -> str:
    payload = {
        "recommended_size": recommended_size,
        "variant_id": variant_id,
        "cited_measurements_cm": dict(cited if cited is not None else {"chest_cm": 60.96}),
        "reply_text": reply_text,
        "action": action,
        "escalation_reason": escalation_reason,
    }
    return json.dumps(payload, sort_keys=True)


def _subscriber_with_llm(env: TurnkeyEnv, llm: FakeLlmAdapter) -> TurnkeyAutopilotSubscriber:
    return TurnkeyAutopilotSubscriber(env.facade, llm_adapter=cast(LlmGatewayAdapter, llm))


def _seed_draft_table(env: TurnkeyEnv, size_table_id: str = "st_draft") -> None:
    SizingInquiryRepository(env.conn).create_size_table(
        SkuSizeTableRecord(
            size_table_id=size_table_id,
            product_id="prod_1",
            version=2,
            status="draft_parsed",
            source_kind="shopify_html",
            fit_notes=None,
            measurements_json="{}",
            ig_media_ids_json="[]",
            approved_by=None,
            approved_at_utc=None,
            created_at_utc=env.clock.now_iso(),
        )
    )


@pytest.mark.parametrize("plan_tier", ["free_byo_ai", "paid_high_volume"])
async def test_non_paid_turnkey_tiers_perform_zero_llm_calls(
    env: TurnkeyEnv, plan_tier: str
) -> None:
    StoreConfigRepository(env.conn).update_fields({"plan_tier": plan_tier}, env.clock)
    inquiry_id = _new_inquiry(env)
    llm = FakeLlmAdapter([_llm_response(_decision_content())])
    subscriber = _subscriber_with_llm(env, llm)

    result = await subscriber.handle_event("ig.sizing_inquiry_received", {"inquiry_id": inquiry_id})

    assert result == {"handled": False, "reason": "plan_tier_not_paid_turnkey"}
    assert llm.calls == []
    assert env.recorder.requests == []
    stored = SizingInquiryRepository(env.conn).get_inquiry(inquiry_id)
    assert stored is not None and stored.status == "awaiting_agent"


async def test_paid_turnkey_grounded_reply_succeeds_through_facade_once(env: TurnkeyEnv) -> None:
    inquiry_id = _new_inquiry(env)
    fenced = f"```json\n{_decision_content()}\n```"
    llm = FakeLlmAdapter([_llm_response(fenced)])
    subscriber = _subscriber_with_llm(env, llm)

    result = await subscriber.handle_event("ig.sizing_inquiry_received", {"inquiry_id": inquiry_id})

    assert result["handled"] is True
    assert result["outcome"] == "replied"
    assert result["llm_calls"] == 1
    assert len(llm.calls) == 1
    call = llm.calls[0]
    assert call["model"] == DEFAULT_LLM_MODEL
    assert call["max_tokens"] == TURNKEY_MAX_TOKENS == 800
    assert call["timeout_seconds"] == TURNKEY_TIMEOUT_SECONDS == 10.0
    response_format = cast(dict[str, Any], call["response_format"])
    assert response_format["type"] == "json_schema"
    schema = cast(dict[str, Any], response_format["json_schema"])
    assert schema["strict"] is True
    messages = cast(list[dict[str, str]], call["messages"])
    assert messages[0]["role"] == "system"
    assert SIZING_AGENT_POLICY in messages[0]["content"]
    assert messages[1]["role"] == "user"
    assert '"inquiry"' in messages[1]["content"]
    assert "approved_size_table" in messages[1]["content"]
    assert "boxy fit; size up for an oversized look" in messages[1]["content"]
    assert env.facade.send_attempts == 1
    assert env.facade.escalations == []
    assert len(env.recorder.requests) == 1
    sent_request = env.recorder.requests[0]
    assert sent_request.method == "POST"
    assert "/meta/conn_meta/" in str(sent_request.url)
    stored = SizingInquiryRepository(env.conn).get_inquiry(inquiry_id)
    assert stored is not None and stored.status == "replied"
    assert stored.recommended_size == "L"
    assert stored.variant_id == "var_l"


async def test_paid_turnkey_ungrounded_replies_rejected_twice_then_escalates(
    env: TurnkeyEnv,
) -> None:
    inquiry_id = _new_inquiry(env)
    ungrounded = _llm_response(
        _decision_content(
            cited={"chest_cm": 55.0},
            reply_text="Size L measures 55.0 cm at the chest and fits great.",
        )
    )
    llm = FakeLlmAdapter([ungrounded, ungrounded])
    subscriber = _subscriber_with_llm(env, llm)

    result = await subscriber.handle_event("ig.sizing_inquiry_received", {"inquiry_id": inquiry_id})

    assert result["handled"] is True
    assert result["outcome"] == "escalated"
    assert result["llm_calls"] == 2
    assert len(llm.calls) == 2
    second_messages = cast(list[dict[str, str]], llm.calls[1]["messages"])
    assert len(second_messages) == 3
    assert "UNGROUNDED_MEASUREMENT" in second_messages[-1]["content"]
    assert env.facade.send_attempts == 2
    assert len(env.facade.escalations) == 1
    assert "UNGROUNDED_MEASUREMENT" in env.facade.escalations[0]["reason"]
    assert env.recorder.requests == []
    stored = SizingInquiryRepository(env.conn).get_inquiry(inquiry_id)
    assert stored is not None and stored.status == "escalated"
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 0


async def test_paid_turnkey_one_corrective_retry_recovers(env: TurnkeyEnv) -> None:
    inquiry_id = _new_inquiry(env)
    bad = _llm_response(
        _decision_content(
            cited={"chest_cm": 55.0},
            reply_text="Size L measures 55.0 cm at the chest.",
        )
    )
    good = _llm_response(_decision_content(cited={"chest_cm": 60.96}))
    llm = FakeLlmAdapter([bad, good])
    subscriber = _subscriber_with_llm(env, llm)

    result = await subscriber.handle_event("ig.sizing_inquiry_received", {"inquiry_id": inquiry_id})

    assert result["handled"] is True
    assert result["outcome"] == "replied"
    assert result["llm_calls"] == 2
    assert env.facade.send_attempts == 2
    assert env.facade.escalations == []
    assert len(env.recorder.requests) == 1
    stored = SizingInquiryRepository(env.conn).get_inquiry(inquiry_id)
    assert stored is not None and stored.status == "replied"
    assert StoreConfigRepository(env.conn).get().replies_used_this_period == 1


async def test_paid_turnkey_out_of_stock_corrective_retry_recovers(env: TurnkeyEnv) -> None:
    shopify = ShopifyRepository(env.conn)
    variant_l = shopify.get_variant("var_l")
    assert variant_l is not None
    shopify.upsert_variant(variant_l.model_copy(update={"available_qty": 0}))
    inquiry_id = _new_inquiry(env)
    oos = _llm_response(_decision_content(cited={"chest_cm": 60.96}))
    in_stock = _llm_response(
        _decision_content(
            recommended_size="M",
            variant_id="var_m",
            cited={"chest_cm": 58.0},
            reply_text="Size M fits best with a 58.0 cm chest measurement.",
        )
    )
    llm = FakeLlmAdapter([oos, in_stock])
    subscriber = _subscriber_with_llm(env, llm)

    result = await subscriber.handle_event("ig.sizing_inquiry_received", {"inquiry_id": inquiry_id})

    assert result["handled"] is True
    assert result["outcome"] == "replied"
    assert result["llm_calls"] == 2
    second_messages = cast(list[dict[str, str]], llm.calls[1]["messages"])
    assert "OUT_OF_STOCK" in second_messages[-1]["content"]
    assert env.facade.send_attempts == 2
    assert env.facade.escalations == []
    assert len(env.recorder.requests) == 1
    stored = SizingInquiryRepository(env.conn).get_inquiry(inquiry_id)
    assert stored is not None and stored.status == "replied"
    assert stored.recommended_size == "M"
    assert stored.variant_id == "var_m"


async def test_paid_turnkey_out_of_stock_escalates_after_two_steps(env: TurnkeyEnv) -> None:
    shopify = ShopifyRepository(env.conn)
    variant_l = shopify.get_variant("var_l")
    assert variant_l is not None
    shopify.upsert_variant(variant_l.model_copy(update={"available_qty": 0}))
    inquiry_id = _new_inquiry(env)
    oos = _llm_response(_decision_content(cited={"chest_cm": 60.96}))
    llm = FakeLlmAdapter([oos, oos])
    subscriber = _subscriber_with_llm(env, llm)

    result = await subscriber.handle_event("ig.sizing_inquiry_received", {"inquiry_id": inquiry_id})

    assert result["outcome"] == "escalated"
    assert result["llm_calls"] == 2
    assert env.facade.send_attempts == 2
    assert len(env.facade.escalations) == 1
    assert "OUT_OF_STOCK" in env.facade.escalations[0]["reason"]
    assert env.recorder.requests == []
    stored = SizingInquiryRepository(env.conn).get_inquiry(inquiry_id)
    assert stored is not None and stored.status == "escalated"


async def test_paid_turnkey_invalid_json_retries_once_then_escalates(env: TurnkeyEnv) -> None:
    inquiry_id = _new_inquiry(env)
    llm = FakeLlmAdapter(
        [
            _llm_response('["not", "an", "object"]'),
            _llm_response(json.dumps({"unexpected": True})),
        ]
    )
    subscriber = _subscriber_with_llm(env, llm)

    result = await subscriber.handle_event("ig.sizing_inquiry_received", {"inquiry_id": inquiry_id})

    assert result["outcome"] == "escalated"
    assert result["llm_calls"] == 2
    assert len(llm.calls) == 2
    assert env.facade.send_attempts == 0
    assert len(env.facade.escalations) == 1
    stored = SizingInquiryRepository(env.conn).get_inquiry(inquiry_id)
    assert stored is not None and stored.status == "escalated"


async def test_turnkey_decider_direct_llm_escalation_action(env: TurnkeyEnv) -> None:
    inquiry_id = _new_inquiry(env)
    llm = FakeLlmAdapter(
        [
            _llm_response(
                _decision_content(
                    action="escalate",
                    escalation_reason="refund request needs a human",
                    reply_text="I am escalating this to the founder.",
                    cited={},
                )
            )
        ]
    )
    decider = TurnkeyDecider(env.facade, cast(LlmGatewayAdapter, llm))

    result = await decider.handle_inquiry(inquiry_id)

    assert result["outcome"] == "escalated"
    assert result["llm_calls"] == 1
    assert env.facade.send_attempts == 0
    stored = SizingInquiryRepository(env.conn).get_inquiry(inquiry_id)
    assert stored is not None and stored.status == "escalated"


async def test_paid_turnkey_drop_and_xray_notifications_escape_and_link(
    env: TurnkeyEnv,
) -> None:
    StoreConfigRepository(env.conn).update_fields(
        {
            "slack_channel_id": "#alerts",
            "founder_email": "founder@example.com",
        },
        env.clock,
    )
    _seed_draft_table(env)
    slack = FakeSlackAdapter()
    resend = FakeResendAdapter()
    subscriber = TurnkeyAutopilotSubscriber(
        env.facade,
        slack_adapter=cast(SlackGatewayAdapter, slack),
        resend_adapter=cast(ResendGatewayAdapter, resend),
        base_url="https://sprite.example.com",
    )
    title = '<script>alert("drop")</script> & Co'

    drop_result = await subscriber.handle_event(
        "drop.product_detected",
        {
            "product_id": "prod_1",
            "title": title,
            "handle": "boxy-hoodie",
            "status": "active",
            "has_approved_size_table": False,
        },
    )

    assert drop_result["handled"] is True
    assert drop_result["action_type"] == "approve_size_table"
    notification = cast(dict[str, Any], drop_result["notification"])
    assert notification == {"slack_sent": True, "email_sent": True, "errors": []}
    assert len(slack.messages) == 1
    blocks_json = json.dumps(slack.messages[0]["blocks"])
    token_match = re.search(
        r"https://sprite\.example\.com/actions/(act_[A-Za-z0-9_-]+)", blocks_json
    )
    assert token_match is not None
    token = token_match.group(1)
    assert len(resend.emails) == 1
    html_body = str(resend.emails[0]["html"])
    assert "&lt;script&gt;alert(&quot;drop&quot;)&lt;/script&gt; &amp; Co" in html_body
    assert "<script>alert" not in html_body
    assert f"https://sprite.example.com/actions/{token}" in html_body
    action_record = ActionTokenService(env.conn, env.clock).preview_token(token)
    assert action_record is not None
    assert action_record.action_type == "approve_size_table"
    assert action_record.target_id == "st_draft"
    assert env.recorder.requests == []

    xray_result = await subscriber.handle_event(
        "xray.alert_triggered",
        {
            "check_id": "size_curve_cash_trap",
            "confidence": "verified",
            "estimated_leak_cents": 105000,
            "headline": '<b>Leak</b> & "cash trap"',
            "evidence": [],
        },
    )

    assert xray_result["handled"] is True
    assert xray_result["action_type"] == "pause_outbound"
    xray_notification = cast(dict[str, Any], xray_result["notification"])
    assert xray_notification == {"slack_sent": True, "email_sent": True, "errors": []}
    assert len(slack.messages) == 2
    xray_blocks_json = json.dumps(slack.messages[1]["blocks"])
    xray_match = re.search(
        r"https://sprite\.example\.com/actions/(act_[A-Za-z0-9_-]+)", xray_blocks_json
    )
    assert xray_match is not None
    xray_token = xray_match.group(1)
    assert len(resend.emails) == 2
    xray_html = str(resend.emails[1]["html"])
    assert "&lt;b&gt;Leak&lt;/b&gt; &amp; &quot;cash trap&quot;" in xray_html
    assert "<b>Leak</b>" not in xray_html
    assert f"https://sprite.example.com/actions/{xray_token}" in xray_html
    xray_record = ActionTokenService(env.conn, env.clock).preview_token(xray_token)
    assert xray_record is not None
    assert xray_record.action_type == "pause_outbound"
    assert xray_record.target_id == "store_config"


async def test_turnkey_drop_notification_defaults_to_public_base_url(env: TurnkeyEnv) -> None:
    StoreConfigRepository(env.conn).update_fields(
        {
            "slack_channel_id": "#alerts",
            "founder_email": "founder@example.com",
        },
        env.clock,
    )
    _seed_draft_table(env)
    slack = FakeSlackAdapter()
    resend = FakeResendAdapter()
    subscriber = TurnkeyAutopilotSubscriber(
        env.facade,
        slack_adapter=cast(SlackGatewayAdapter, slack),
        resend_adapter=cast(ResendGatewayAdapter, resend),
    )

    result = await subscriber.handle_event(
        "drop.product_detected",
        {"product_id": "prod_1", "title": "Boxy Hoodie"},
    )

    assert result["handled"] is True
    assert len(slack.messages) == 1
    blocks_json = json.dumps(slack.messages[0]["blocks"])
    expected_prefix = f"{env.settings.public_base_url.rstrip('/')}/actions/act_"
    assert expected_prefix in blocks_json
    assert len(resend.emails) == 1


async def test_turnkey_rejects_non_https_base_url_in_production(env: TurnkeyEnv) -> None:
    StoreConfigRepository(env.conn).update_fields(
        {
            "slack_channel_id": "#alerts",
            "founder_email": "founder@example.com",
        },
        env.clock,
    )
    _seed_draft_table(env)
    env.settings.app_env = "production"
    env.settings.public_base_url = "http://insecure.example.test"
    slack = FakeSlackAdapter()
    resend = FakeResendAdapter()
    subscriber = TurnkeyAutopilotSubscriber(
        env.facade,
        slack_adapter=cast(SlackGatewayAdapter, slack),
        resend_adapter=cast(ResendGatewayAdapter, resend),
        base_url="http://also-insecure.example.test",
    )

    drop_result = await subscriber.handle_event(
        "drop.product_detected",
        {
            "product_id": "prod_1",
            "title": "Boxy Hoodie",
            "base_url": "http://payload-insecure.example.test",
        },
    )

    assert drop_result["handled"] is False
    assert drop_result["reason"] == "notification_failed"
    assert drop_result["error"] == "ValueError"
    assert slack.messages == []
    assert resend.emails == []
    assert env.conn.execute("SELECT COUNT(*) FROM action_tokens").fetchone()[0] == 0

    xray_result = await subscriber.handle_event(
        "xray.alert_triggered",
        {"check_id": "size_curve_cash_trap", "headline": "Cash trap"},
    )

    assert xray_result["handled"] is False
    assert xray_result["reason"] == "notification_failed"
    assert xray_result["error"] == "ValueError"
    assert slack.messages == []
    assert resend.emails == []
    assert env.conn.execute("SELECT COUNT(*) FROM action_tokens").fetchone()[0] == 0


async def test_live_app_uses_durable_turnkey_dispatch_with_injected_consumer(
    tmp_path: Path,
) -> None:
    class Consumer:
        def __init__(self) -> None:
            self.events: list[tuple[str, dict[str, Any]]] = []
            self.close_calls = 0

        async def handle_event(self, event_name: str, payload: Mapping[str, Any]) -> dict[str, Any]:
            self.events.append((event_name, dict(payload)))
            return {"handled": True}

        async def aclose(self) -> None:
            self.close_calls += 1

    consumer = Consumer()
    settings = TovaraSettings(data_dir=tmp_path, app_env="local")
    app = create_live_sprite_app(
        settings=settings,
        clock=ManualClock(),
        turnkey_consumer_factory=lambda _facade: cast(Any, consumer),
    )
    StoreConfigRepository(app.state.conn).update_fields(
        {"plan_tier": "paid_turnkey"}, app.state.clock
    )
    emit_event_sync(
        app.state.conn,
        app.state.clock,
        "drop.product_detected",
        {"product_id": "prod_1"},
    )
    try:
        assert await app.state.runner.run_once() is True
        assert consumer.events == [("drop.product_detected", {"product_id": "prod_1"})]
    finally:
        await app.state.runner.aclose()
        assert consumer.close_calls == 0
        await consumer.aclose()
        assert consumer.close_calls == 1
        await app.state.facade.aclose()
        await app.state.event_service.aclose()
        await asyncio.to_thread(app.state.conn.close)


@pytest.mark.parametrize("plan_tier", ["paid_turnkey", "free_byo_ai"])
async def test_live_app_meta_webhook_dispatches_default_turnkey_consumer(
    tmp_path: Path, plan_tier: str
) -> None:
    token = f"whk_{secrets.token_hex(8)}"
    llm_requests: list[httpx.Request] = []

    def gateway_receive(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/v22.0/mid_live"):
            return httpx.Response(
                200,
                json={
                    "id": "mid_live",
                    "message": "Which hoodie size?",
                    "from": {"id": "user_live"},
                },
            )
        if request.url.path.endswith("/chat/completions"):
            llm_requests.append(request)
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": _decision_content()}}]},
            )
        if request.url.path.endswith("/v22.0/ig_live/messages"):
            return httpx.Response(200, json={"message_id": "reply_live"})
        return httpx.Response(200, json={"ok": True})

    settings = TovaraSettings(
        data_dir=tmp_path / plan_tier,
        gateway_base_url="http://sprite.internal/v1/gateway",
        connector_ids={
            "meta": "conn_meta",
            "llm": "conn_llm",
            "slack": "conn_slack",
            "resend": "conn_resend",
        },
        app_env="local",
    )
    clock = ManualClock()
    app = create_live_sprite_app(
        settings=settings,
        clock=clock,
        http_transport=httpx.MockTransport(gateway_receive),
    )
    conn = cast(sqlite3.Connection, app.state.conn)
    _seed_catalog(conn, clock)
    StoreConfigRepository(conn).update_fields(
        {
            "shop_domain": "shop.example.com",
            "plan_tier": plan_tier,
            "ig_user_id": "ig_live",
            "webhook_ingress_token_hash": hash_capability_token(token),
        },
        clock,
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            response = await client.post(
                f"/webhooks/meta/{token}",
                json={
                    "object": "instagram",
                    "entry": [{"messaging": [{"message": {"mid": "mid_live"}}]}],
                },
            )
            assert response.status_code == 202
            assert await app.state.runner.drain() >= 1
            clock.advance(settings.dm_debounce_ms / 1000)
            await app.state.runner.drain()
        stored = SizingInquiryRepository(conn).get_inquiry_by_external_event_id("mid_live")
        assert stored is not None
        assert len(llm_requests) == (1 if plan_tier == "paid_turnkey" else 0)
        expected_status = "replied" if plan_tier == "paid_turnkey" else "awaiting_agent"
        assert stored.status == expected_status
    finally:
        await app.state.runner.aclose()
        await app.state.turnkey_consumer.aclose()
        await app.state.facade.aclose()
        await app.state.event_service.aclose()
        await asyncio.to_thread(conn.close)


async def test_turnkey_dispatch_raises_when_consumer_reports_decider_failure() -> None:
    class FailedConsumer:
        async def handle_event(
            self, _event_name: str, _payload: Mapping[str, Any]
        ) -> dict[str, Any]:
            return {"handled": False, "reason": "decider_failed"}

    with pytest.raises(RuntimeError, match="turnkey_dispatch failed: decider_failed"):
        await run_turnkey_dispatch(
            payload={"event_name": "drop.product_detected", "event_payload": {"product_id": "p"}},
            consumer=cast(Any, FailedConsumer()),
        )


async def test_turnkey_notifications_are_best_effort_and_never_raise(env: TurnkeyEnv) -> None:
    StoreConfigRepository(env.conn).update_fields(
        {
            "slack_channel_id": "#alerts",
            "founder_email": "founder@example.com",
        },
        env.clock,
    )
    _seed_draft_table(env)
    subscriber = TurnkeyAutopilotSubscriber(
        env.facade,
        slack_adapter=cast(SlackGatewayAdapter, FakeSlackAdapter(fail=True)),
        resend_adapter=cast(ResendGatewayAdapter, FakeResendAdapter(fail=True)),
        base_url="https://sprite.example.com",
    )

    result = await subscriber.handle_event(
        "drop.product_detected",
        {
            "product_id": "prod_1",
            "title": "Boxy Hoodie",
            "handle": "boxy-hoodie",
            "status": "active",
            "has_approved_size_table": False,
        },
    )

    assert result["handled"] is True
    notification = cast(dict[str, Any], result["notification"])
    assert notification == {
        "slack_sent": False,
        "email_sent": False,
        "errors": ["slack:RuntimeError", "email:RuntimeError"],
    }
    assert "act_" not in json.dumps(notification)


def test_turnkey_service_source_hygiene_and_sql_isolation(tmp_path: Path) -> None:
    service_copy = tmp_path / "services" / "turnkey_client"
    service_copy.parent.mkdir(parents=True)
    shutil.copytree(
        _SERVICE_DIR,
        service_copy,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    tests_copy = tmp_path / "tests"
    tests_copy.mkdir()
    shutil.copy2(_TEST_FILE, tests_copy / _TEST_FILE.name)

    assert find_service_sql_violations(tmp_path) == []
    assert find_async_db_violations_in_root(tmp_path) == []
    assert find_backend_line_violations(tmp_path) == []
    assert scan_hygiene(tmp_path) == []
