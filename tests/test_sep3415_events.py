"""SSRF, Standard Webhooks, SEP-3415 events, and webhook subscription tests."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import socket
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from tests.clock import ManualClock
from tovara_core.events import (
    EVENT_DEFINITIONS,
    EVENT_NAMES,
    OutboxRunner,
    Sep3415EventService,
    SsrfBlockedError,
    WebhookVerificationError,
    is_blocked_ip,
    list_event_definitions,
    pin_request_url,
    sign_standard_webhook,
    validate_callback_url,
    verify_standard_webhook,
)
from tovara_core.settings import TovaraSettings
from tovara_core.storage import EventsOutboxRepository, initialize_schema, open_sqlite


@dataclass
class EventEnv:
    conn: sqlite3.Connection
    clock: ManualClock
    settings: TovaraSettings


@pytest.fixture
def env(tmp_path: Path) -> Iterator[EventEnv]:
    clock = ManualClock()
    settings = TovaraSettings(data_dir=tmp_path, app_env="local")
    conn = open_sqlite(tmp_path / "tovara.sqlite")
    initialize_schema(conn, clock, settings=settings)
    try:
        yield EventEnv(conn=conn, clock=clock, settings=settings)
    finally:
        conn.close()


def _resolver_for(*addresses: str) -> Callable[..., list[Any]]:
    def resolve(_host: str, _port: int, **kwargs: Any) -> list[Any]:
        del kwargs
        return list(addresses)

    return resolve


def _failing_resolver(_host: str, _port: int, **kwargs: Any) -> list[Any]:
    del kwargs
    raise socket.gaierror("dns resolution failed")


class ReceiverState:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.deliveries: list[dict[str, Any]] = []


def _make_receiver(secret: str, state: ReceiverState) -> Callable[[httpx.Request], httpx.Response]:
    def receive(request: httpx.Request) -> httpx.Response:
        state.requests.append(request)
        message_id = request.headers.get("webhook-id")
        timestamp = request.headers.get("webhook-timestamp")
        signature = request.headers.get("webhook-signature")
        assert message_id is not None
        assert timestamp is not None
        assert signature is not None
        assert request.headers.get("content-type", "").startswith("application/json")
        assert verify_standard_webhook(
            secret=secret,
            message_id=message_id,
            timestamp=int(timestamp),
            payload=request.content,
            signature_header=signature,
        )
        decoded: object = json.loads(request.content)
        assert isinstance(decoded, dict)
        body = cast(dict[str, Any], decoded)
        if body.get("type") == "verification":
            return httpx.Response(200, json={"challenge": body["challenge"]})
        state.deliveries.append(body)
        return httpx.Response(200, json={"ok": True})

    return receive


def test_ssrf_rejects_sprite_internal_in_every_env() -> None:
    resolver = _resolver_for("93.184.216.34")
    for app_env in ("local", "staging", "production"):
        with pytest.raises(SsrfBlockedError):
            validate_callback_url(
                "https://sprite.internal/v1/gateway/shopify/conn_1/x",
                app_env=app_env,
                resolver=resolver,
            )
        with pytest.raises(SsrfBlockedError):
            validate_callback_url(
                "https://metadata.internal/hook",
                app_env=app_env,
                resolver=resolver,
            )


@pytest.mark.parametrize(
    "address",
    [
        "169.254.169.254",
        "10.0.0.5",
        "172.16.5.4",
        "192.168.1.10",
        "::1",
        "::ffff:10.0.0.5",
        "fe80::1",
        "0.0.0.0",
        "224.0.0.1",
    ],
)
def test_ssrf_rejects_non_public_resolved_addresses_outside_local(address: str) -> None:
    with pytest.raises(SsrfBlockedError):
        validate_callback_url(
            "https://hooks.example.com/hook",
            app_env="production",
            resolver=_resolver_for(address),
        )


def test_ssrf_rejects_scheme_userinfo_host_and_dns_failures() -> None:
    public = _resolver_for("93.184.216.34")
    with pytest.raises(SsrfBlockedError):
        validate_callback_url("http://example.com/hook", app_env="production", resolver=public)
    with pytest.raises(SsrfBlockedError):
        validate_callback_url(
            "https://user:pass@example.com/hook", app_env="production", resolver=public
        )
    with pytest.raises(SsrfBlockedError):
        validate_callback_url("https:///hook", app_env="production", resolver=public)
    with pytest.raises(SsrfBlockedError):
        validate_callback_url("https://localhost/hook", app_env="production", resolver=public)
    with pytest.raises(SsrfBlockedError):
        validate_callback_url(
            "https://hooks.example.com/hook", app_env="production", resolver=_failing_resolver
        )
    with pytest.raises(SsrfBlockedError):
        validate_callback_url(
            "https://hooks.example.com/hook", app_env="production", resolver=_resolver_for()
        )


def test_ssrf_allows_local_loopback_http_and_public_addresses() -> None:
    local_ips = validate_callback_url(
        "http://127.0.0.1:8080/hook",
        app_env="local",
        resolver=_resolver_for("127.0.0.1"),
    )
    assert local_ips == ("127.0.0.1",)
    assert not is_blocked_ip("127.0.0.1", allow_loopback=True)
    assert is_blocked_ip("127.0.0.1", allow_loopback=False)
    public_ips = validate_callback_url(
        "https://hooks.example.com/hook",
        app_env="production",
        resolver=_resolver_for("93.184.216.34"),
    )
    assert public_ips == ("93.184.216.34",)

    def getaddrinfo_like(_host: str, _port: int, **kwargs: Any) -> list[Any]:
        del kwargs
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]

    assert validate_callback_url(
        "https://hooks.example.com/hook",
        app_env="local",
        resolver=getaddrinfo_like,
    ) == ("93.184.216.34",)


def test_pin_request_url_rewrites_host_with_original_host_and_sni() -> None:
    pinned_url, host_header, extensions = pin_request_url(
        "https://hooks.example.com:8443/sep3415?x=1", ("93.184.216.34",)
    )
    assert pinned_url == "https://93.184.216.34:8443/sep3415?x=1"
    assert host_header == "hooks.example.com:8443"
    assert extensions == {"sni_hostname": "hooks.example.com"}
    ipv6_url, ipv6_host, ipv6_extensions = pin_request_url(
        "https://[2001:db8::10]/hook", ("2001:db8::20",)
    )
    assert ipv6_url == "https://[2001:db8::20]/hook"
    assert ipv6_host == "[2001:db8::10]"
    assert ipv6_extensions == {"sni_hostname": "2001:db8::10"}
    with pytest.raises(SsrfBlockedError):
        pin_request_url("https://hooks.example.com/hook", ())


def test_standard_webhook_signature_matches_manual_hmac() -> None:
    raw_key = b"tovara-webhook-key"
    encoded = base64.b64encode(raw_key).decode("ascii")
    secret = f"whsec_{encoded}"
    message_id = "msg_123"
    timestamp = 1767225600
    payload = b'{"eventId":"evt_1","name":"ig.sizing_inquiry_received"}'
    headers = sign_standard_webhook(
        secret=secret,
        message_id=message_id,
        timestamp=timestamp,
        payload=payload,
    )
    assert headers["webhook-id"] == message_id
    assert headers["webhook-timestamp"] == str(timestamp)
    signed = f"{message_id}.{timestamp}.{payload.decode('utf-8')}".encode()
    expected = "v1," + base64.b64encode(hmac.new(raw_key, signed, hashlib.sha256).digest()).decode(
        "ascii"
    )
    assert headers["webhook-signature"] == expected
    assert verify_standard_webhook(
        secret=secret,
        message_id=message_id,
        timestamp=timestamp,
        payload=payload,
        signature_header=headers["webhook-signature"],
    )
    assert verify_standard_webhook(
        secret=secret,
        message_id=message_id,
        timestamp=timestamp,
        payload=payload,
        signature_header=f"v1,bogus {headers['webhook-signature']}",
    )
    assert not verify_standard_webhook(
        secret=secret,
        message_id=message_id,
        timestamp=timestamp,
        payload=b'{"tampered":true}',
        signature_header=headers["webhook-signature"],
    )
    assert not verify_standard_webhook(
        secret="whsec_b3RoZXIta2V5",
        message_id=message_id,
        timestamp=timestamp,
        payload=payload,
        signature_header=headers["webhook-signature"],
    )
    unpadded_secret = f"whsec_{encoded.rstrip('=')}"
    raw_headers = sign_standard_webhook(
        secret=unpadded_secret,
        message_id=message_id,
        timestamp=timestamp,
        payload=payload.decode("utf-8"),
    )
    assert raw_headers["webhook-signature"] == expected


def test_events_list_returns_exactly_four_definitions() -> None:
    definitions = list_event_definitions()
    assert len(definitions) == 4
    assert len(EVENT_DEFINITIONS) == 4
    assert [item["name"] for item in definitions] == list(EVENT_NAMES)
    assert EVENT_NAMES == (
        "drop.product_detected",
        "ig.sizing_inquiry_received",
        "xray.alert_triggered",
        "billing.cap_or_failover_triggered",
    )
    for definition in definitions:
        assert isinstance(definition["description"], str)
        assert definition["modes"] == ["webhook", "poll"]
        assert isinstance(definition["inputSchema"], dict)
        assert definition["inputSchema"]["type"] == "object"
        assert isinstance(definition["payloadSchema"], dict)
        assert definition["payloadSchema"]["type"] == "object"


async def test_subscribe_handshake_signed_delivery_and_unsubscribe(env: EventEnv) -> None:
    raw_key = b"receiver-secret"
    secret = f"whsec_{base64.b64encode(raw_key).decode('ascii')}"
    callback_url = "https://hooks.example.com/sep3415"
    resolver = _resolver_for("93.184.216.34")
    state = ReceiverState()
    transport = httpx.MockTransport(_make_receiver(secret, state))
    service = Sep3415EventService(
        env.conn,
        env.settings,
        env.clock,
        http_transport=transport,
        resolver=resolver,
    )
    runner = OutboxRunner(
        env.conn,
        env.settings,
        env.clock,
        http_transport=transport,
        event_service=service,
        resolver=resolver,
    )
    try:
        result = await service.subscribe_webhook(
            name="ig.sizing_inquiry_received",
            delivery_url=callback_url,
            delivery_secret=secret,
            arguments={"product_id": "prod_1"},
            ttl_ms=60_000,
        )
        assert result["resultType"] == "complete"
        subscription_id = str(result["id"])
        assert subscription_id.startswith("sub_")
        assert result["refreshBefore"] == "2026-01-01T00:01:00.000Z"
        assert result["cursor"] == "cur_0"
        assert result["truncated"] is False
        assert len(state.requests) == 1
        handshake = state.requests[0]
        assert handshake.method == "POST"
        assert handshake.url.host == "93.184.216.34"
        assert handshake.url.path == "/sep3415"
        assert handshake.headers["host"] == "hooks.example.com"
        assert handshake.extensions["sni_hostname"] == "hooks.example.com"
        handshake_body = cast(dict[str, Any], json.loads(handshake.content))
        assert set(handshake_body) == {"type", "challenge"}
        assert handshake_body["type"] == "verification"
        assert isinstance(handshake_body["challenge"], str)

        event = service.emit_event(
            "ig.sizing_inquiry_received",
            {"inquiry_id": "inq_1", "status": "awaiting_agent"},
        )
        processed = await runner.drain()
        assert processed == 1
        assert len(state.deliveries) == 1
        assert len(state.requests) == 2
        delivery_request = state.requests[1]
        assert delivery_request.url.host == "93.184.216.34"
        assert delivery_request.url.path == "/sep3415"
        assert delivery_request.headers["host"] == "hooks.example.com"
        assert delivery_request.extensions["sni_hostname"] == "hooks.example.com"
        envelope = state.deliveries[0]
        assert envelope == {
            "eventId": event.event_id,
            "name": "ig.sizing_inquiry_received",
            "timestamp": event.created_at_utc,
            "data": {"inquiry_id": "inq_1", "status": "awaiting_agent"},
            "cursor": f"cur_{event.seq}",
        }
        subscription = EventsOutboxRepository(env.conn).get_event_subscription(subscription_id)
        assert subscription is not None
        assert subscription.last_delivered_seq == event.seq
        assert subscription.active == 1
        assert subscription.callback_url == callback_url

        unsubscribed = await service.unsubscribe(subscription_id)
        assert unsubscribed == {"id": subscription_id, "unsubscribed": True}
        assert await service.unsubscribe(subscription_id) == {
            "id": subscription_id,
            "unsubscribed": False,
        }
        service.emit_event("ig.sizing_inquiry_received", {"inquiry_id": "inq_2"})
        assert await runner.drain() == 0
        assert len(state.requests) == 2
        assert len(state.deliveries) == 1
    finally:
        await runner.aclose()
        await service.aclose()


async def test_subscribe_ssrf_attempt_makes_zero_http_requests(env: EventEnv) -> None:
    state = ReceiverState()
    transport = httpx.MockTransport(_make_receiver("secret", state))
    resolver = _resolver_for("93.184.216.34")
    service = Sep3415EventService(
        env.conn,
        env.settings,
        env.clock,
        http_transport=transport,
        resolver=resolver,
    )
    try:
        with pytest.raises(SsrfBlockedError):
            await service.subscribe_webhook(
                name="ig.sizing_inquiry_received",
                delivery_url="https://sprite.internal/v1/gateway/shopify/conn_1",
                delivery_secret="secret",
            )
        assert state.requests == []
    finally:
        await service.aclose()
    link_local = Sep3415EventService(
        env.conn,
        env.settings,
        env.clock,
        http_transport=transport,
        resolver=_resolver_for("169.254.169.254"),
    )
    try:
        with pytest.raises(SsrfBlockedError):
            await link_local.subscribe_webhook(
                name="ig.sizing_inquiry_received",
                delivery_url="https://hooks.example.com/steal",
                delivery_secret="secret",
            )
        assert state.requests == []
    finally:
        await link_local.aclose()


async def test_subscribe_rejects_failed_verification_challenge(env: EventEnv) -> None:
    requests: list[httpx.Request] = []

    def receive(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"challenge": "wrong-challenge"})

    service = Sep3415EventService(
        env.conn,
        env.settings,
        env.clock,
        http_transport=httpx.MockTransport(receive),
        resolver=_resolver_for("93.184.216.34"),
    )
    try:
        with pytest.raises(WebhookVerificationError):
            await service.subscribe_webhook(
                name="ig.sizing_inquiry_received",
                delivery_url="https://hooks.example.com/sep3415",
                delivery_secret="secret",
            )
        assert len(requests) == 1
    finally:
        await service.aclose()


async def test_stateless_poll_cursor_ordering_and_has_more(env: EventEnv) -> None:
    service = Sep3415EventService(
        env.conn,
        env.settings,
        env.clock,
        resolver=_resolver_for("93.184.216.34"),
    )
    try:
        first = service.emit_event("ig.sizing_inquiry_received", {"inquiry_id": "inq_1"})
        second = service.emit_event("ig.sizing_inquiry_received", {"inquiry_id": "inq_2"})
        third = service.emit_event("ig.sizing_inquiry_received", {"inquiry_id": "inq_3"})
        other = service.emit_event("drop.product_detected", {"product_id": "prod_1"})

        page = await service.poll_events(name="ig.sizing_inquiry_received", limit=2)
        page_events = cast(list[dict[str, Any]], page["events"])
        assert page["hasMore"] is True
        assert [event["eventId"] for event in page_events] == [
            first.event_id,
            second.event_id,
        ]
        assert [event["cursor"] for event in page_events] == [
            f"cur_{first.seq}",
            f"cur_{second.seq}",
        ]
        assert page_events[0]["name"] == "ig.sizing_inquiry_received"
        assert page_events[0]["timestamp"] == first.created_at_utc
        assert page_events[0]["data"] == {"inquiry_id": "inq_1"}
        assert page["nextCursor"] == f"cur_{second.seq}"

        page_two = await service.poll_events(
            name="ig.sizing_inquiry_received",
            cursor=str(page["nextCursor"]),
            limit=2,
        )
        page_two_events = cast(list[dict[str, Any]], page_two["events"])
        assert page_two["hasMore"] is False
        assert [event["eventId"] for event in page_two_events] == [third.event_id]
        assert page_two["nextCursor"] == f"cur_{third.seq}"

        empty_page = await service.poll_events(
            name="ig.sizing_inquiry_received",
            cursor=str(page_two["nextCursor"]),
        )
        assert empty_page["events"] == []
        assert empty_page["hasMore"] is False
        assert empty_page["nextCursor"] == f"cur_{third.seq}"

        from_zero = await service.poll_events(
            name="ig.sizing_inquiry_received",
            cursor="cur_0",
            limit=1,
        )
        from_zero_events = cast(list[dict[str, Any]], from_zero["events"])
        assert [event["eventId"] for event in from_zero_events] == [first.event_id]
        assert from_zero["hasMore"] is True

        other_page = await service.poll_events(name="drop.product_detected")
        other_events = cast(list[dict[str, Any]], other_page["events"])
        assert [event["eventId"] for event in other_events] == [other.event_id]
    finally:
        await service.aclose()


async def test_event_service_validates_names_cursors_limits_and_ttl(env: EventEnv) -> None:
    state = ReceiverState()
    transport = httpx.MockTransport(_make_receiver("secret", state))
    service = Sep3415EventService(
        env.conn,
        env.settings,
        env.clock,
        http_transport=transport,
        resolver=_resolver_for("93.184.216.34"),
    )
    try:
        with pytest.raises(ValueError):
            await service.poll_events(name="unknown.event")
        with pytest.raises(ValueError):
            await service.poll_events(name="ig.sizing_inquiry_received", cursor="bad")
        with pytest.raises(ValueError):
            await service.poll_events(name="ig.sizing_inquiry_received", cursor="cur_-1")
        with pytest.raises(ValueError):
            await service.poll_events(name="ig.sizing_inquiry_received", limit=0)
        with pytest.raises(ValueError):
            await service.subscribe_webhook(
                name="unknown.event",
                delivery_url="https://hooks.example.com/hook",
                delivery_secret="secret",
            )
        with pytest.raises(ValueError):
            await service.subscribe_webhook(
                name="ig.sizing_inquiry_received",
                delivery_url="https://hooks.example.com/hook",
                delivery_secret="secret",
                cursor="not-a-cursor",
            )
        with pytest.raises(ValueError):
            await service.subscribe_webhook(
                name="ig.sizing_inquiry_received",
                delivery_url="https://hooks.example.com/hook",
                delivery_secret="secret",
                ttl_ms=0,
            )
        assert state.requests == []
    finally:
        await service.aclose()
