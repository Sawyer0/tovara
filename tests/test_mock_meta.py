"""Tests for the standalone Meta Graph v22.0 sandbox service."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, cast

import httpx
import pytest
from fastapi import Body, FastAPI
from services.mock_meta import MockMetaError, MockMetaStore, create_mock_meta_app

from tests.clock import ManualClock
from tovara_core.gateway import (
    GatewayTransportError,
    MetaCommentPacer,
    MetaGatewayAdapter,
    MetaReadPacer,
    SpritesGatewayClient,
)
from tovara_core.settings import TovaraSettings


def _json_object(response: httpx.Response) -> dict[str, Any]:
    return cast(dict[str, Any], response.json())


async def test_get_comment_and_message_with_fields_filtering() -> None:
    app = create_mock_meta_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://mock-meta") as client:
        seeded_comment = await client.post(
            "/mock/seed/comment",
            json={
                "comment_id": "comment_1",
                "text": "What size for a 32 inch waist?",
                "media_id": "media_drop_9",
                "from_id": "igsid_customer_1",
                "from_username": "sizing_customer",
                "timestamp": "2026-12-30T10:00:00.000Z",
            },
        )
        assert seeded_comment.status_code == 200
        comment_payload = _json_object(seeded_comment)
        assert comment_payload == {
            "id": "comment_1",
            "text": "What size for a 32 inch waist?",
            "from": {"id": "igsid_customer_1", "username": "sizing_customer"},
            "media": {"id": "media_drop_9"},
            "timestamp": "2026-12-30T10:00:00.000Z",
        }

        seeded_message = await client.post(
            "/mock/seed/message",
            json={
                "message_id": "mid_seed_1",
                "text": "Do you have size L in stock?",
                "from_id": "igsid_customer_2",
                "created_time": "2026-12-30T10:01:00.000Z",
            },
        )
        assert seeded_message.status_code == 200
        message_payload = _json_object(seeded_message)
        assert message_payload == {
            "id": "mid_seed_1",
            "message": "Do you have size L in stock?",
            "from": {"id": "igsid_customer_2"},
            "created_time": "2026-12-30T10:01:00.000Z",
        }

        full_comment = await client.get("/v22.0/comment_1")
        assert full_comment.status_code == 200
        assert _json_object(full_comment) == comment_payload

        filtered_comment = await client.get(
            "/v22.0/comment_1", params={"fields": "text,from,media,missing_field"}
        )
        assert filtered_comment.status_code == 200
        filtered = _json_object(filtered_comment)
        assert list(filtered) == ["id", "text", "from", "media"]
        assert filtered["text"] == comment_payload["text"]
        assert filtered["from"] == comment_payload["from"]
        assert filtered["media"] == comment_payload["media"]

        full_message = await client.get("/v22.0/mid_seed_1")
        assert full_message.status_code == 200
        assert _json_object(full_message) == message_payload

        filtered_message = await client.get("/v22.0/mid_seed_1", params={"fields": "message,from"})
        assert filtered_message.status_code == 200
        filtered_message_payload = _json_object(filtered_message)
        assert list(filtered_message_payload) == ["id", "message", "from"]
        assert filtered_message_payload["message"] == message_payload["message"]

        missing = await client.get("/v22.0/unknown_object")
        assert missing.status_code == 404
        assert _json_object(missing) == {
            "error": {
                "message": "Unsupported get request for object unknown_object",
                "type": "GraphMethodException",
                "code": 100,
            }
        }


async def test_private_reply_once_per_comment_and_dm_reply() -> None:
    store = MockMetaStore()
    app = create_mock_meta_app(store=store)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://mock-meta") as client:
        seed_response = await client.post(
            "/mock/seed/comment",
            json={
                "comment_id": "comment_42",
                "text": "Sizing help please",
                "media_id": "media_drop_2",
                "from_id": "igsid_customer_42",
                "from_username": "runner_up",
                "timestamp": "2026-12-30T10:02:00.000Z",
            },
        )
        assert seed_response.status_code == 200

        first_reply = await client.post(
            "/v22.0/ig_user_1/messages",
            json={
                "recipient": {"comment_id": "comment_42"},
                "message": {"text": "Size M fits true to size."},
            },
        )
        assert first_reply.status_code == 200
        reply_payload = _json_object(first_reply)
        assert reply_payload["recipient_id"] == "igsid_customer_42"
        assert isinstance(reply_payload["message_id"], str)
        assert reply_payload["message_id"].startswith("mid_")

        duplicate_reply = await client.post(
            "/v22.0/ig_user_1/messages",
            json={
                "recipient": {"comment_id": "comment_42"},
                "message": {"text": "Size M fits true to size."},
            },
        )
        assert duplicate_reply.status_code == 400
        assert _json_object(duplicate_reply) == {
            "error": {
                "message": "This comment already received an Instagram private reply",
                "type": "OAuthException",
                "code": 100,
            }
        }

        unknown_comment = await client.post(
            "/v22.0/ig_user_1/messages",
            json={
                "recipient": {"comment_id": "comment_missing"},
                "message": {"text": "Hello"},
            },
        )
        assert unknown_comment.status_code == 400
        assert _json_object(unknown_comment)["error"]["message"] == "Comment not found"

        dm_reply = await client.post(
            "/v22.0/ig_user_1/messages",
            json={
                "recipient": {"id": "igsid_dm_9"},
                "message": {"text": "Size L is back in stock."},
            },
        )
        assert dm_reply.status_code == 200
        dm_payload = _json_object(dm_reply)
        assert dm_payload["recipient_id"] == "igsid_dm_9"
        assert dm_payload["message_id"].startswith("mid_")

        both_recipients = await client.post(
            "/v22.0/ig_user_1/messages",
            json={
                "recipient": {"id": "igsid_dm_9", "comment_id": "comment_42"},
                "message": {"text": "Hello"},
            },
        )
        assert both_recipients.status_code == 400
        assert _json_object(both_recipients)["error"]["type"] == "GraphMethodException"

        empty_text = await client.post(
            "/v22.0/ig_user_1/messages",
            json={"recipient": {"id": "igsid_dm_9"}, "message": {"text": "   "}},
        )
        assert empty_text.status_code == 400

        missing_text = await client.post(
            "/v22.0/ig_user_1/messages",
            json={"recipient": {"id": "igsid_dm_9"}, "message": {}},
        )
        assert missing_text.status_code == 400

        replies_response = await client.get("/mock/replies")
        assert replies_response.status_code == 200
        replies = cast(list[dict[str, Any]], _json_object(replies_response)["replies"])
        assert len(replies) == 2
        assert replies[0]["comment_id"] == "comment_42"
        assert replies[0]["recipient_kind"] == "comment"
        assert replies[0]["recipient_id"] == "igsid_customer_42"
        assert replies[0]["text"] == "Size M fits true to size."
        assert replies[0]["ig_user_id"] == "ig_user_1"
        assert replies[1]["recipient_kind"] == "dm"
        assert replies[1]["recipient_id"] == "igsid_dm_9"
        assert "comment_id" not in replies[1]

        state_response = await client.get("/mock/state")
        assert state_response.status_code == 200
        state = _json_object(state_response)
        assert "comment_42" in cast(dict[str, Any], state["comments"])
        assert len(cast(list[dict[str, Any]], state["replies"])) == 2

        reset_response = await client.post("/mock/reset")
        assert reset_response.status_code == 200
        assert _json_object(reset_response) == {"reset": True}
        reset_state = _json_object(await client.get("/mock/state"))
        assert reset_state == {"comments": {}, "messages": {}, "replies": []}


async def test_webhook_trigger_comment_and_message_delivery() -> None:
    received: list[dict[str, Any]] = []
    receiver_app = FastAPI()

    @receiver_app.post("/webhooks/meta/{token}")
    async def receive_webhook(
        token: str, payload: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        received.append({"token": token, "payload": payload})
        return {"received": True, "token": token}

    app = create_mock_meta_app(
        webhook_url="http://sprite.test/webhooks/meta/token123",
        http_transport=httpx.ASGITransport(app=receiver_app),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://mock-meta") as client:
        comment_response = await client.post(
            "/mock/trigger/comment",
            json={
                "comment_id": "comment_trigger_1",
                "text": "Would size M work?",
                "media_id": "media_drop_3",
                "from_id": "igsid_customer_77",
                "from_username": "drop_shopper",
                "timestamp": "2026-12-30T10:03:00.000Z",
                "ig_user_id": "ig_user_9",
            },
        )
        assert comment_response.status_code == 200
        comment_result = _json_object(comment_response)
        assert comment_result["webhook_status_code"] == 200
        comment_body = cast(dict[str, Any], comment_result["comment"])
        assert comment_body["id"] == "comment_trigger_1"

        message_response = await client.post(
            "/mock/trigger/message",
            json={
                "message_id": "mid_trigger_1",
                "text": "Is the tee restocked?",
                "from_id": "igsid_customer_88",
                "created_time": "2026-12-30T10:04:00.000Z",
                "ig_user_id": "ig_user_9",
            },
        )
        assert message_response.status_code == 200
        message_result = _json_object(message_response)
        assert message_result["webhook_status_code"] == 200
        message_body = cast(dict[str, Any], message_result["message"])
        assert message_body["id"] == "mid_trigger_1"

    assert len(received) == 2
    assert received[0]["token"] == "token123"
    comment_webhook = cast(dict[str, Any], received[0]["payload"])
    assert comment_webhook["object"] == "instagram"
    comment_entry = cast(list[dict[str, Any]], comment_webhook["entry"])[0]
    assert comment_entry["id"] == "ig_user_9"
    comment_change = cast(list[dict[str, Any]], comment_entry["changes"])[0]
    assert comment_change["field"] == "comments"
    comment_value = cast(dict[str, Any], comment_change["value"])
    assert comment_value["id"] == "comment_trigger_1"
    assert comment_value["text"] == "Would size M work?"
    assert comment_value["from"] == {"id": "igsid_customer_77", "username": "drop_shopper"}

    message_webhook = cast(dict[str, Any], received[1]["payload"])
    assert message_webhook["object"] == "instagram"
    message_entry = cast(list[dict[str, Any]], message_webhook["entry"])[0]
    message_change = cast(list[dict[str, Any]], message_entry["changes"])[0]
    assert message_change["field"] == "messages"
    message_value = cast(dict[str, Any], message_change["value"])
    assert message_value["sender"] == {"id": "igsid_customer_88"}
    assert message_value["recipient"] == {"id": "ig_user_9"}
    assert message_value["message"] == {"mid": "mid_trigger_1", "text": "Is the tee restocked?"}


async def test_webhook_trigger_requires_configured_url() -> None:
    app = create_mock_meta_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://mock-meta") as client:
        response = await client.post(
            "/mock/trigger/comment",
            json={"comment_id": "comment_no_url", "text": "No url"},
        )
        assert response.status_code == 400
        assert _json_object(response)["detail"] == "webhook_url is not configured"


def test_store_uses_injected_clock_for_default_timestamps() -> None:
    clock = ManualClock()
    store = MockMetaStore(clock=clock)
    comment = store.seed_comment(
        comment_id="comment_clock",
        text="Clock check",
        media_id="media_clock",
        from_id="igsid_clock",
    )
    message = store.seed_message(message_id="mid_clock", text="Clock DM", from_id="igsid_clock")
    assert comment["timestamp"] == "2026-01-01T00:00:00.000Z"
    assert message["created_time"] == "2026-01-01T00:00:00.000Z"
    assert store.now_epoch() == 1767225600


def test_store_error_payload_and_copies() -> None:
    store = MockMetaStore()
    seeded = store.seed_comment(
        comment_id="comment_copy",
        text="Copy check",
        media_id="media_1",
        from_id="igsid_customer_1",
        timestamp="2026-12-30T10:05:00.000Z",
    )
    seeded["text"] = "mutated"
    fetched = store.get_object("comment_copy")
    assert fetched["text"] == "Copy check"

    error = MockMetaError(400, "Bad request", error_type="OAuthException", code=42)
    assert error.to_payload() == {
        "error": {"message": "Bad request", "type": "OAuthException", "code": 42}
    }


async def test_meta_gateway_adapter_round_trip_through_mock_meta(tmp_path: Path) -> None:
    mock_store = MockMetaStore()
    mock_app = create_mock_meta_app(store=mock_store)
    outer_app = FastAPI()
    outer_app.mount("/meta/conn-meta", mock_app)

    mock_store.seed_comment(
        comment_id="comment_integration_1",
        text="What size fits a 32 inch waist?",
        media_id="media_drop_5",
        from_id="igsid_customer_int",
        from_username="integration_customer",
        timestamp="2026-12-30T10:06:00.000Z",
    )
    mock_store.seed_message(
        message_id="mid_integration_1",
        text="Do you recommend size M?",
        from_id="igsid_customer_int",
        created_time="2026-12-30T10:07:00.000Z",
    )

    settings = TovaraSettings(
        gateway_base_url="http://connector.test",
        connector_ids={"meta": "conn-meta"},
        data_dir=tmp_path,
    )
    clock = ManualClock()

    async def fake_sleep(seconds: float) -> None:
        clock.advance(seconds)

    http_client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=outer_app),
        base_url="http://connector.test",
    )
    try:
        gateway_client = SpritesGatewayClient(settings, clock=clock, http_client=http_client)
        adapter = MetaGatewayAdapter(
            gateway_client,
            ig_user_id="ig_user_1",
            read_pacer=MetaReadPacer(settings.meta_read_rps, clock=clock, sleep=fake_sleep),
            comment_pacer=MetaCommentPacer(
                settings.meta_comment_hourly_cap, clock=clock, sleep=fake_sleep
            ),
        )

        fetched_comment = await adapter.fetch_comment("comment_integration_1")
        assert fetched_comment["text"] == "What size fits a 32 inch waist?"
        assert fetched_comment["from"]["id"] == "igsid_customer_int"
        assert fetched_comment["media"]["id"] == "media_drop_5"
        assert fetched_comment["timestamp"] == "2026-12-30T10:06:00.000Z"

        reply = await adapter.send_private_reply(
            "comment_integration_1", "Size M fits a 32 inch waist true to size."
        )
        assert reply["recipient_id"] == "igsid_customer_int"
        assert isinstance(reply["message_id"], str)
        assert reply["message_id"].startswith("mid_")

        mock_client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=mock_app),
            base_url="http://mock-meta",
        )
        async with mock_client:
            replies_response = await mock_client.get("/mock/replies")
            replies = cast(list[dict[str, Any]], _json_object(replies_response)["replies"])
        assert len(replies) == 1
        assert replies[0]["comment_id"] == "comment_integration_1"
        assert replies[0]["text"] == "Size M fits a 32 inch waist true to size."

        with pytest.raises(GatewayTransportError) as error_info:
            await adapter.send_private_reply("comment_integration_1", "Duplicate reply")
        assert error_info.value.kind == "client_4xx"
        assert error_info.value.status_code == 400

        fetched_message = await adapter.fetch_message("mid_integration_1")
        assert fetched_message["message"] == "Do you recommend size M?"
        assert fetched_message["from"]["id"] == "igsid_customer_int"

        dm_reply = await adapter.send_dm_reply("igsid_customer_int", "hi")
        assert dm_reply["recipient_id"] == "igsid_customer_int"
        assert isinstance(dm_reply["message_id"], str)
        assert dm_reply["message_id"].startswith("mid_")
    finally:
        await http_client.aclose()
