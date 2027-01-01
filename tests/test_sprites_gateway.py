"""Sprites Connector Gateway client, adapters, pacing, and task-hold tests."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs

import httpx
import pytest
import respx

from tests.clock import ManualClock
from tovara_core.gateway import (
    GatewayTransportError,
    LlmGatewayAdapter,
    MetaCommentPacer,
    MetaGatewayAdapter,
    MetaReadPacer,
    ResendGatewayAdapter,
    ShopifyCostPacer,
    ShopifyGatewayAdapter,
    SlackGatewayAdapter,
    SpritesGatewayClient,
    SpriteTaskHoldClient,
    StripeGatewayAdapter,
)
from tovara_core.settings import TovaraSettings

_BASE = "http://sprite.internal/v1/gateway"
_CONNECTOR_IDS = {
    "shopify": "conn_shopify",
    "meta": "conn_meta",
    "slack": "conn_slack",
    "stripe": "conn_stripe",
    "resend": "conn_resend",
    "llm": "conn_llm",
}


class SleepRecorder:
    """Record injected sleep delays and optionally advance a ManualClock."""

    def __init__(self, clock: ManualClock | None = None) -> None:
        self.delays: list[float] = []
        self._clock = clock

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)
        if self._clock is not None:
            self._clock.advance(delay)


def _settings(tmp_path: Path) -> TovaraSettings:
    return TovaraSettings(
        connector_ids=dict(_CONNECTOR_IDS),
        gateway_base_url=_BASE,
        data_dir=tmp_path,
    )


def _header_names(request: httpx.Request) -> set[str]:
    return {name.lower() for name in request.headers}


def _assert_no_auth_headers(request: httpx.Request) -> None:
    lowered = _header_names(request)
    assert "authorization" not in lowered
    assert "x-shopify-access-token" not in lowered


def _route_requests(route: Any) -> list[httpx.Request]:
    calls = cast(list[Any], route.calls)
    return [cast(httpx.Request, call.request) for call in calls]


def _assert_close(actual: float, expected: float) -> None:
    assert abs(actual - expected) <= 1e-9


def _assert_delays(actual: list[float], expected: list[float]) -> None:
    assert len(actual) == len(expected)
    for observed, wanted in zip(actual, expected, strict=True):
        _assert_close(observed, wanted)


def _mock_ok(request: httpx.Request) -> httpx.Response:
    assert request.method == "GET"
    return httpx.Response(200, json={"ok": True})


def test_gateway_transport_error_exposes_kind_status_and_message() -> None:
    error = GatewayTransportError("client_4xx", 404, "not found")

    assert error.kind == "client_4xx"
    assert error.status_code == 404
    assert error.message == "not found"
    assert str(error) == "not found"


async def test_request_builds_url_preserves_query_and_strips_auth_headers(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    client = SpritesGatewayClient(settings, sleep=SleepRecorder())
    expected_url = f"{_BASE}/shopify/conn_shopify/admin/api/2026-10/graphql.json?foo=bar"
    with respx.mock(assert_all_called=True) as router:
        route = router.get(expected_url).mock(return_value=httpx.Response(200, json={"ok": True}))
        result = await client.request_json(
            "shopify",
            "/admin/api/2026-10/graphql.json?foo=bar",
            headers={
                "Authorization": "Bearer secret",
                "Proxy-Authorization": "Basic secret",
                "x-shopify-access-token": "shpss_secret",
                "X-Api-Key": "key_secret",
                "Cookie": "session=secret",
                "X-Custom": "yes",
            },
        )
        assert result == {"ok": True}
        assert route.call_count == 1
        request = _route_requests(route)[0]
        assert str(request.url) == expected_url
        _assert_no_auth_headers(request)
        lowered_headers = _header_names(request)
        for forbidden_header in ("proxy-authorization", "x-api-key", "cookie"):
            assert forbidden_header not in lowered_headers
        assert request.headers["x-custom"] == "yes"
    assert client.settings is settings
    assert client.clock.now_utc().tzinfo is not None
    await client.aclose()


async def test_request_resolves_override_connector_ids_and_rejects_missing(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path).model_copy(update={"connector_ids": {}})
    client = SpritesGatewayClient(
        settings,
        connector_ids={"stripe": "override_stripe"},
        sleep=SleepRecorder(),
    )
    with respx.mock(assert_all_called=True) as router:
        route = router.get(f"{_BASE}/stripe/override_stripe/v1/balance?expand=1").mock(
            return_value=httpx.Response(200, json={"available": []})
        )
        result = await client.request_json("stripe", "v1/balance?expand=1")
        assert result == {"available": []}
        assert route.call_count == 1
    with pytest.raises(ValueError):
        await client.request_json("shopify", "graphql.json")
    with pytest.raises(ValueError):
        await client.request_json("", "graphql.json")
    await client.aclose()


def test_has_binding_reports_configured_and_missing_services() -> None:
    client = SpritesGatewayClient(TovaraSettings(connector_ids={"gorgias": "conn_gorgias"}))
    assert client.has_binding("gorgias") is True
    assert client.has_binding("klaviyo") is False


def test_settings_connector_binding_check_supports_override_ids() -> None:
    from tovara_core.settings_connectors import has_connector_binding

    settings = TovaraSettings()
    assert has_connector_binding(settings, "gorgias") is False
    assert has_connector_binding(settings, "gorgias", {"gorgias": "conn_gorgias"}) is True


async def test_structured_custom_api_bindings_route_stripe_and_meta_independently(
    tmp_path: Path,
) -> None:
    settings = TovaraSettings.model_validate(
        {
            "data_dir": tmp_path,
            "gateway_base_url": _BASE,
            "connector_ids": {
                "stripe": {"provider": "custom_api", "connection_id": "c_stripe"},
                "meta": {"provider": "custom_api", "connection_id": "c_meta"},
            },
        }
    )
    client = SpritesGatewayClient(settings)
    with respx.mock(assert_all_called=True) as router:
        stripe_route = router.get(f"{_BASE}/custom_api/c_stripe/v1/checkout/sessions/cs_1").mock(
            return_value=httpx.Response(200, json={"id": "cs_1"})
        )
        meta_route = router.get(
            f"{_BASE}/custom_api/c_meta/v22.0/m_1?fields=id,message,from,created_time"
        ).mock(return_value=httpx.Response(200, json={"id": "m_1"}))
        await StripeGatewayAdapter(client).fetch_checkout_session("cs_1")
        await MetaGatewayAdapter(client).fetch_message("m_1")
        assert stripe_route.call_count == 1
        assert meta_route.call_count == 1
    assert client.resolve_binding("stripe") == ("custom_api", "c_stripe")
    assert client.resolve_binding("meta") == ("custom_api", "c_meta")
    await client.aclose()


async def test_legacy_stripe_provider_binding_remains_supported(tmp_path: Path) -> None:
    settings = TovaraSettings(
        data_dir=tmp_path,
        gateway_base_url=_BASE,
        connector_ids={"shopify": "c_shop", "custom_api": "c_stripe"},
        stripe_provider="custom_api",
    )
    client = SpritesGatewayClient(settings)
    assert client.resolve_binding("shopify") == ("shopify", "c_shop")
    assert client.resolve_binding("stripe") == ("custom_api", "c_stripe")
    await client.aclose()


async def test_stripe_boolean_form_values_are_lowercase(tmp_path: Path) -> None:
    client = SpritesGatewayClient(_settings(tmp_path), sleep=SleepRecorder())
    with respx.mock(assert_all_called=True) as router:
        route = router.post(f"{_BASE}/stripe/conn_stripe/v1/checkout/sessions").mock(
            return_value=httpx.Response(200, json={"id": "cs_1"})
        )
        await StripeGatewayAdapter(client).create_checkout_session(
            {"allow_promotion_codes": True, "metadata": {"enabled": False}}
        )
        assert route.call_count == 1
        assert _route_requests(route)[0].content.decode() == (
            "allow_promotion_codes=true&metadata%5Benabled%5D=false"
        )
    await client.aclose()


async def test_request_retries_5xx_with_exponential_backoff_and_jitter(
    tmp_path: Path,
) -> None:
    recorder = SleepRecorder()
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=4,
        base_backoff_seconds=0.25,
        max_backoff_seconds=8.0,
        sleep=recorder,
        random_value=lambda: 0.5,
    )
    url = f"{_BASE}/shopify/conn_shopify/graphql.json"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(url).mock(
            side_effect=[
                httpx.Response(503),
                httpx.Response(500),
                httpx.Response(200, json={"data": {"ok": 1}}),
            ]
        )
        result = await client.request_json(
            "shopify", "graphql.json", method="POST", json_body={"query": "{}"}
        )
        assert result == {"data": {"ok": 1}}
        assert route.call_count == 3
    _assert_delays(recorder.delays, [0.25, 0.5])
    await client.aclose()


async def test_request_backoff_applies_jitter_and_cap(tmp_path: Path) -> None:
    recorder = SleepRecorder()
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=3,
        base_backoff_seconds=1.0,
        max_backoff_seconds=1.5,
        sleep=recorder,
        random_value=lambda: 0.0,
    )
    url = f"{_BASE}/shopify/conn_shopify/graphql.json"
    with respx.mock(assert_all_called=True) as router:
        route = router.get(url).mock(side_effect=[httpx.Response(502)] * 3)
        with pytest.raises(GatewayTransportError):
            await client.request_json("shopify", "graphql.json")
        assert route.call_count == 3
    _assert_delays(recorder.delays, [0.5, 0.75])
    await client.aclose()


async def test_request_exhausts_retries_and_raises_post_connect_5xx(
    tmp_path: Path,
) -> None:
    recorder = SleepRecorder()
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=3,
        base_backoff_seconds=0.25,
        sleep=recorder,
        random_value=lambda: 0.5,
    )
    url = f"{_BASE}/shopify/conn_shopify/graphql.json"
    with respx.mock(assert_all_called=True) as router:
        route = router.get(url).mock(return_value=httpx.Response(500))
        with pytest.raises(GatewayTransportError) as error:
            await client.request_json("shopify", "graphql.json")
        assert route.call_count == 3
    assert error.value.kind == "post_connect_5xx"
    assert error.value.status_code == 500
    assert error.value.message == "Gateway returned status 500"
    _assert_delays(recorder.delays, [0.25, 0.5])
    await client.aclose()


async def test_request_rate_limited_retries_and_honors_retry_after(
    tmp_path: Path,
) -> None:
    recorder = SleepRecorder()
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=2,
        base_backoff_seconds=0.25,
        sleep=recorder,
        random_value=lambda: 0.5,
    )
    url = f"{_BASE}/shopify/conn_shopify/graphql.json"
    with respx.mock(assert_all_called=True) as router:
        route = router.get(url).mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "1.5"}),
                httpx.Response(429, headers={"Retry-After": "1.5"}),
            ]
        )
        with pytest.raises(GatewayTransportError) as error:
            await client.request_json("shopify", "graphql.json")
        assert route.call_count == 2
    assert error.value.kind == "rate_limited"
    assert error.value.status_code == 429
    _assert_delays(recorder.delays, [1.5])
    await client.aclose()


async def test_request_rate_limited_clamps_retry_after_and_rejects_non_finite(
    tmp_path: Path,
) -> None:
    clamp_recorder = SleepRecorder()
    clamped_client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=2,
        base_backoff_seconds=0.25,
        sleep=clamp_recorder,
        random_value=lambda: 0.5,
    )
    url = f"{_BASE}/shopify/conn_shopify/graphql.json"
    with respx.mock(assert_all_called=True) as router:
        router.get(url).mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "86400"}),
                httpx.Response(429, headers={"Retry-After": "86400"}),
            ]
        )
        with pytest.raises(GatewayTransportError) as clamped_error:
            await clamped_client.request_json("shopify", "graphql.json")
    assert clamped_error.value.kind == "rate_limited"
    _assert_delays(clamp_recorder.delays, [30.0])
    await clamped_client.aclose()

    non_finite_recorder = SleepRecorder()
    non_finite_client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=2,
        base_backoff_seconds=0.25,
        sleep=non_finite_recorder,
        random_value=lambda: 0.5,
    )
    with respx.mock(assert_all_called=True) as router:
        router.get(url).mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "inf"}),
                httpx.Response(429, headers={"Retry-After": "inf"}),
            ]
        )
        with pytest.raises(GatewayTransportError):
            await non_finite_client.request_json("shopify", "graphql.json")
    _assert_delays(non_finite_recorder.delays, [0.25])
    await non_finite_client.aclose()


async def test_request_connect_errors_retry_then_raise_pre_connect(
    tmp_path: Path,
) -> None:
    recorder = SleepRecorder()
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=3,
        base_backoff_seconds=0.25,
        sleep=recorder,
        random_value=lambda: 0.5,
    )
    url = f"{_BASE}/shopify/conn_shopify/graphql.json"
    with respx.mock(assert_all_called=True) as router:
        route = router.get(url).mock(side_effect=httpx.ConnectError("dns failed"))
        with pytest.raises(GatewayTransportError) as error:
            await client.request_json("shopify", "graphql.json")
        assert route.call_count == 3
    assert error.value.kind == "pre_connect"
    assert error.value.status_code is None
    _assert_delays(recorder.delays, [0.25, 0.5])
    await client.aclose()


async def test_request_connect_timeout_is_pre_connect_even_without_retries(
    tmp_path: Path,
) -> None:
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=1,
        sleep=SleepRecorder(),
    )
    url = f"{_BASE}/shopify/conn_shopify/graphql.json"
    with respx.mock(assert_all_called=True) as router:
        route = router.get(url).mock(side_effect=httpx.ConnectTimeout("slow"))
        with pytest.raises(GatewayTransportError) as error:
            await client.request_json("shopify", "graphql.json")
        assert route.call_count == 1
    assert error.value.kind == "pre_connect"
    assert error.value.status_code is None
    await client.aclose()


async def test_request_client_4xx_never_retries(tmp_path: Path) -> None:
    recorder = SleepRecorder()
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=4,
        sleep=recorder,
    )
    url = f"{_BASE}/shopify/conn_shopify/graphql.json"
    with respx.mock(assert_all_called=True) as router:
        route = router.get(url).mock(return_value=httpx.Response(404, json={"error": "missing"}))
        with pytest.raises(GatewayTransportError) as error:
            await client.request_json("shopify", "graphql.json")
        assert route.call_count == 1
    assert error.value.kind == "client_4xx"
    assert error.value.status_code == 404
    assert recorder.delays == []
    await client.aclose()


async def test_retry_post_connect_false_raises_500_without_retry(
    tmp_path: Path,
) -> None:
    recorder = SleepRecorder()
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=4,
        sleep=recorder,
    )
    url = f"{_BASE}/meta/conn_meta/v22.0/ig_1/messages"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(url).mock(return_value=httpx.Response(500))
        with pytest.raises(GatewayTransportError) as error:
            await client.request_json(
                "meta",
                "v22.0/ig_1/messages",
                method="POST",
                json_body={},
                retry_post_connect=False,
            )
        assert route.call_count == 1
    assert error.value.kind == "post_connect_5xx"
    assert error.value.status_code == 500
    assert recorder.delays == []
    await client.aclose()


async def test_retry_post_connect_false_raises_timeout_without_retry(
    tmp_path: Path,
) -> None:
    recorder = SleepRecorder()
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=4,
        sleep=recorder,
    )
    url = f"{_BASE}/meta/conn_meta/v22.0/ig_1/messages"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(url).mock(side_effect=httpx.ReadTimeout("too slow"))
        with pytest.raises(GatewayTransportError) as error:
            await client.request_json(
                "meta",
                "v22.0/ig_1/messages",
                method="POST",
                json_body={},
                retry_post_connect=False,
            )
        assert route.call_count == 1
    assert error.value.kind == "timeout"
    assert error.value.status_code is None
    assert recorder.delays == []
    await client.aclose()


@pytest.mark.parametrize(
    "transport_error",
    [httpx.ReadError("reset"), httpx.RemoteProtocolError("bad protocol")],
    ids=["read_error", "remote_protocol_error"],
)
async def test_retry_post_connect_false_classifies_other_transport_errors_as_post_connect(
    tmp_path: Path, transport_error: httpx.HTTPError
) -> None:
    recorder = SleepRecorder()
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=4,
        sleep=recorder,
    )
    url = f"{_BASE}/meta/conn_meta/v22.0/ig_1/messages"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(url).mock(side_effect=transport_error)
        with pytest.raises(GatewayTransportError) as error:
            await client.request_json(
                "meta",
                "v22.0/ig_1/messages",
                method="POST",
                json_body={},
                retry_post_connect=False,
            )
        assert route.call_count == 1
    assert error.value.kind == "post_connect_5xx"
    assert error.value.status_code is None
    assert recorder.delays == []
    await client.aclose()


async def test_request_timeout_retries_when_post_connect_retry_enabled(
    tmp_path: Path,
) -> None:
    recorder = SleepRecorder()
    client = SpritesGatewayClient(
        _settings(tmp_path),
        max_attempts=2,
        base_backoff_seconds=0.25,
        sleep=recorder,
        random_value=lambda: 0.5,
    )
    url = f"{_BASE}/shopify/conn_shopify/graphql.json"
    with respx.mock(assert_all_called=True) as router:
        route = router.get(url).mock(
            side_effect=[
                httpx.ReadTimeout("slow"),
                httpx.Response(200, json={"ok": True}),
            ]
        )
        result = await client.request_json("shopify", "graphql.json")
        assert result == {"ok": True}
        assert route.call_count == 2
    _assert_delays(recorder.delays, [0.25])
    await client.aclose()


async def test_request_invalid_json_on_success_raises_post_connect_5xx(
    tmp_path: Path,
) -> None:
    client = SpritesGatewayClient(_settings(tmp_path), sleep=SleepRecorder())
    url = f"{_BASE}/shopify/conn_shopify/graphql.json"
    with respx.mock(assert_all_called=True) as router:
        route = router.get(url).mock(
            return_value=httpx.Response(
                200,
                content=b"not-json",
                headers={"content-type": "application/json"},
            )
        )
        with pytest.raises(GatewayTransportError) as error:
            await client.request_json("shopify", "graphql.json", retry_post_connect=False)
        assert route.call_count == 1
    assert error.value.kind == "post_connect_5xx"
    assert error.value.status_code == 200
    assert error.value.message == "Invalid JSON response"
    await client.aclose()


async def test_client_aclose_leaves_injected_http_client_open(tmp_path: Path) -> None:
    injected = httpx.AsyncClient(transport=httpx.MockTransport(_mock_ok))
    client = SpritesGatewayClient(_settings(tmp_path), http_client=injected)

    await client.aclose()

    assert injected.is_closed is False
    await injected.aclose()


async def test_shopify_adapter_routes_graphql_and_paces_below_floor(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    recorder = SleepRecorder()
    client = SpritesGatewayClient(settings, clock=ManualClock(), sleep=recorder)
    pacer = ShopifyCostPacer(settings.shopify_cost_floor_ratio, sleep=recorder)
    adapter = ShopifyGatewayAdapter(client, pacer=pacer)
    expected_url = f"{_BASE}/shopify/conn_shopify/admin/api/2026-10/graphql.json"
    below_floor: dict[str, Any] = {
        "data": {"orders": {"nodes": []}},
        "extensions": {
            "cost": {
                "throttleStatus": {
                    "currentlyAvailable": 150,
                    "maximumAvailable": 1000,
                    "restoreRate": 50,
                }
            }
        },
    }
    above_floor: dict[str, Any] = {
        "data": {"orders": {"nodes": []}},
        "extensions": {
            "cost": {
                "throttleStatus": {
                    "currentlyAvailable": 500,
                    "maximumAvailable": 1000,
                    "restoreRate": 50,
                }
            }
        },
    }
    with respx.mock(assert_all_called=True) as router:
        route = router.post(expected_url).mock(
            side_effect=[
                httpx.Response(200, json=below_floor),
                httpx.Response(200, json=above_floor),
            ]
        )
        first = await adapter.fetch_orders(lookback_days=30, cursor="cursor-1", page_size=25)
        assert first == below_floor
        _assert_delays(recorder.delays, [1.0])
        second = await adapter.fetch_orders()
        assert second == above_floor
        _assert_delays(recorder.delays, [1.0])
        assert route.call_count == 2
        first_request = _route_requests(route)[0]
        _assert_no_auth_headers(first_request)
        first_body = json.loads(first_request.content)
        first_query = first_body["query"]
        assert "created_at:>='2025-12-02T00:00:00Z'" in first_query
        assert "created_at:>=-" not in first_query
        order_fields = (
            "customer { id }",
            "cancelledAt",
            "displayFulfillmentStatus",
            "fulfillments",
            "refunds",
        )
        for field in order_fields:
            assert field in first_query
        assert "first: 25" in first_query
        assert 'after: "cursor-1"' in first_query
        assert first_body["variables"] == {}
        second_body = json.loads(_route_requests(route)[1].content)
        second_query = second_body["query"]
        assert "created_at:>='2025-10-03T00:00:00Z'" in second_query
        assert "first: 50" in second_query
        assert "after:" not in second_query
    await client.aclose()


async def test_shopify_adapter_fetch_products_and_query_variables(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    recorder = SleepRecorder()
    client = SpritesGatewayClient(settings)
    adapter = ShopifyGatewayAdapter(client, pacer=ShopifyCostPacer(sleep=recorder))
    expected_url = f"{_BASE}/shopify/conn_shopify/admin/api/2026-10/graphql.json"
    payload: dict[str, Any] = {"data": {"products": {"nodes": []}}}
    with respx.mock(assert_all_called=True) as router:
        route = router.post(expected_url).mock(return_value=httpx.Response(200, json=payload))
        result = await adapter.fetch_products(cursor="p2", page_size=20)
        assert result == payload
        body = json.loads(_route_requests(route)[0].content)
        assert "products(first: 20" in body["query"]
        assert 'after: "p2"' in body["query"]
        assert "variants" in body["query"]
        assert "metafields" in body["query"]
        assert "price {" not in body["query"]
        for field in ("descriptionHtml", "publishedAt", "inventoryQuantity", "unitCost"):
            assert field in body["query"]
        _assert_no_auth_headers(_route_requests(route)[0])
        variables_result = await adapter.query_graphql(
            "query One($id: ID!) { node(id: $id) { id } }", {"id": "gid://1"}
        )
        assert variables_result == payload
        variables_body = json.loads(_route_requests(route)[1].content)
        assert variables_body == {
            "query": "query One($id: ID!) { node(id: $id) { id } }",
            "variables": {"id": "gid://1"},
        }
    assert recorder.delays == []
    await client.aclose()


async def test_meta_adapter_fetch_paths_and_read_pacing(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    clock = ManualClock()
    recorder = SleepRecorder(clock)
    client = SpritesGatewayClient(settings, clock=clock)
    adapter = MetaGatewayAdapter(
        client,
        read_pacer=MetaReadPacer(settings.meta_read_rps, clock=clock, sleep=recorder),
        comment_pacer=MetaCommentPacer(
            settings.meta_comment_hourly_cap, clock=clock, sleep=recorder
        ),
    )
    comment_url = f"{_BASE}/meta/conn_meta/v22.0/cmt_1?fields=id,text,from,media,timestamp"
    message_url = f"{_BASE}/meta/conn_meta/v22.0/msg_1?fields=id,message,from,created_time"
    with respx.mock(assert_all_called=True) as router:
        comment_route = router.get(comment_url).mock(
            return_value=httpx.Response(200, json={"id": "cmt_1"})
        )
        message_route = router.get(message_url).mock(
            return_value=httpx.Response(200, json={"id": "msg_1"})
        )
        assert await adapter.fetch_comment("cmt_1") == {"id": "cmt_1"}
        assert recorder.delays == []
        assert await adapter.fetch_message("msg_1") == {"id": "msg_1"}
        _assert_delays(recorder.delays, [1.0 / 1.8])
        assert str(_route_requests(comment_route)[0].url) == comment_url
        assert str(_route_requests(message_route)[0].url) == message_url
        _assert_no_auth_headers(_route_requests(comment_route)[0])
        _assert_no_auth_headers(_route_requests(message_route)[0])
    await client.aclose()


async def test_meta_graph_v22_round_trip_contract(tmp_path: Path) -> None:
    client = SpritesGatewayClient(_settings(tmp_path))
    adapter = MetaGatewayAdapter(client, ig_user_id="ig_user_1")
    comment_url = f"{_BASE}/meta/conn_meta/v22.0/cmt_1?fields=id,text,from,media,timestamp"
    message_url = f"{_BASE}/meta/conn_meta/v22.0/msg_1?fields=id,message,from,created_time"
    reply_url = f"{_BASE}/meta/conn_meta/v22.0/ig_user_1/messages"
    comment_payload = {
        "id": "cmt_1",
        "text": "What size should I get?",
        "from": {"id": "igsid_1"},
        "media": {"id": "media_1"},
        "timestamp": "2026-12-30T12:00:00+0000",
    }
    message_payload = {
        "id": "msg_1",
        "message": "Do you have this in medium?",
        "from": {"id": "igsid_1"},
        "created_time": "2026-12-30T12:01:00+0000",
    }
    with respx.mock(assert_all_called=True) as router:
        comment_route = router.get(comment_url).mock(
            return_value=httpx.Response(200, json=comment_payload)
        )
        message_route = router.get(message_url).mock(
            return_value=httpx.Response(200, json=message_payload)
        )
        reply_route = router.post(reply_url).mock(
            side_effect=[
                httpx.Response(200, json={"id": "reply_1"}),
                httpx.Response(200, json={"id": "reply_2"}),
            ]
        )
        assert await adapter.fetch_comment("cmt_1") == comment_payload
        assert await adapter.fetch_message("msg_1") == message_payload
        assert await adapter.send_private_reply("cmt_1", "Size M fits") == {"id": "reply_1"}
        assert await adapter.send_dm_reply("igsid_1", "Size M fits") == {"id": "reply_2"}

        assert str(_route_requests(comment_route)[0].url) == comment_url
        assert str(_route_requests(message_route)[0].url) == message_url
        reply_requests = _route_requests(reply_route)
        assert [json.loads(request.content) for request in reply_requests] == [
            {"recipient": {"comment_id": "cmt_1"}, "message": {"text": "Size M fits"}},
            {"recipient": {"id": "igsid_1"}, "message": {"text": "Size M fits"}},
        ]
        for request in [
            _route_requests(comment_route)[0],
            _route_requests(message_route)[0],
            *reply_requests,
        ]:
            _assert_no_auth_headers(request)
    await client.aclose()


async def test_meta_adapter_send_private_reply_body_and_no_retry_on_500(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    clock = ManualClock()
    recorder = SleepRecorder(clock)
    client = SpritesGatewayClient(settings, clock=clock, max_attempts=4, sleep=recorder)
    adapter = MetaGatewayAdapter(
        client,
        ig_user_id="ig_user_1",
        read_pacer=MetaReadPacer(clock=clock, sleep=recorder),
        comment_pacer=MetaCommentPacer(clock=clock, sleep=recorder),
    )
    url = f"{_BASE}/meta/conn_meta/v22.0/ig_user_1/messages"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(url).mock(return_value=httpx.Response(500, json={"error": "boom"}))
        with pytest.raises(GatewayTransportError) as error:
            await adapter.send_private_reply("cmt_1", "Size M fits")
        assert route.call_count == 1
        request = _route_requests(route)[0]
        _assert_no_auth_headers(request)
        assert json.loads(request.content) == {
            "recipient": {"comment_id": "cmt_1"},
            "message": {"text": "Size M fits"},
        }
    assert error.value.kind == "post_connect_5xx"
    assert error.value.status_code == 500
    assert recorder.delays == []
    await client.aclose()


async def test_meta_adapter_send_dm_reply_body_and_no_retry_on_500(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    clock = ManualClock()
    recorder = SleepRecorder(clock)
    client = SpritesGatewayClient(settings, clock=clock, max_attempts=4, sleep=recorder)
    adapter = MetaGatewayAdapter(
        client,
        read_pacer=MetaReadPacer(clock=clock, sleep=recorder),
        comment_pacer=MetaCommentPacer(hourly_cap=1, clock=clock, sleep=recorder),
    )
    url = f"{_BASE}/meta/conn_meta/v22.0/ig_explicit/messages"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(url).mock(
            return_value=httpx.Response(502, json={"error": "bad gateway"})
        )
        with pytest.raises(GatewayTransportError) as error:
            await adapter.send_dm_reply("igsid_9", "DM text", ig_user_id="ig_explicit")
        assert route.call_count == 1
        request = _route_requests(route)[0]
        _assert_no_auth_headers(request)
        assert json.loads(request.content) == {
            "recipient": {"id": "igsid_9"},
            "message": {"text": "DM text"},
        }
    assert error.value.kind == "post_connect_5xx"
    assert error.value.status_code == 502
    assert recorder.delays == []
    await client.aclose()


async def test_meta_adapter_comment_pacer_waits_when_configured_cap_reached(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path).model_copy(update={"meta_comment_hourly_cap": 1})
    clock = ManualClock()
    recorder = SleepRecorder(clock)
    client = SpritesGatewayClient(settings, clock=clock, sleep=recorder)
    adapter = MetaGatewayAdapter(
        client,
        ig_user_id="ig_user_1",
        read_pacer=MetaReadPacer(2.0, clock=clock, sleep=recorder),
        comment_pacer=MetaCommentPacer(
            settings.meta_comment_hourly_cap, clock=clock, sleep=recorder
        ),
    )
    url = f"{_BASE}/meta/conn_meta/v22.0/ig_user_1/messages"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(url).mock(
            side_effect=[
                httpx.Response(200, json={"id": "m1"}),
                httpx.Response(200, json={"id": "m2"}),
            ]
        )
        assert await adapter.send_private_reply("c1", "first") == {"id": "m1"}
        assert recorder.delays == []
        assert await adapter.send_private_reply("c2", "second") == {"id": "m2"}
        _assert_delays(recorder.delays, [3600.0])
        assert route.call_count == 2
    await client.aclose()


def test_shopify_cost_pacer_refill_delay_math() -> None:
    pacer = ShopifyCostPacer(floor_ratio=0.2)

    _assert_close(
        pacer.compute_refill_delay(
            {"currentlyAvailable": 150, "maximumAvailable": 1000, "restoreRate": 50}
        ),
        1.0,
    )
    assert (
        pacer.compute_refill_delay(
            {"currentlyAvailable": 200, "maximumAvailable": 1000, "restoreRate": 50}
        )
        == 0.0
    )
    assert (
        pacer.compute_refill_delay(
            {"currentlyAvailable": 900, "maximumAvailable": 1000, "restoreRate": 50}
        )
        == 0.0
    )
    assert pacer.compute_refill_delay({}) == 0.0
    assert (
        pacer.compute_refill_delay(
            {"currentlyAvailable": 10, "maximumAvailable": 0, "restoreRate": 50}
        )
        == 0.0
    )
    assert (
        pacer.compute_refill_delay(
            {"currentlyAvailable": 10, "maximumAvailable": 1000, "restoreRate": 0}
        )
        == 0.0
    )


async def test_shopify_cost_pacer_pause_handles_nested_and_malformed_payloads() -> None:
    recorder = SleepRecorder()
    pacer = ShopifyCostPacer(sleep=recorder)
    payload: dict[str, Any] = {
        "extensions": {
            "cost": {
                "throttleStatus": {
                    "currentlyAvailable": 150,
                    "maximumAvailable": 1000,
                    "restoreRate": 50,
                }
            }
        }
    }

    delay = await pacer.pause_if_below_floor(payload)

    _assert_close(delay, 1.0)
    _assert_delays(recorder.delays, [1.0])
    assert await pacer.pause_if_below_floor({"extensions": "not-a-map"}) == 0.0
    _assert_delays(recorder.delays, [1.0])


async def test_meta_read_pacer_enforces_interval_with_manual_clock() -> None:
    clock = ManualClock()
    recorder = SleepRecorder(clock)
    pacer = MetaReadPacer(2.0, clock=clock, sleep=recorder)

    assert await pacer.wait_for_read() == 0.0
    _assert_close(await pacer.wait_for_read(), 0.5)
    _assert_delays(recorder.delays, [0.5])
    clock.advance(1.0)
    assert await pacer.wait_for_read() == 0.0
    _assert_delays(recorder.delays, [0.5])


async def test_meta_comment_pacer_sliding_window_math() -> None:
    clock = ManualClock()
    recorder = SleepRecorder(clock)
    pacer = MetaCommentPacer(hourly_cap=2, clock=clock, sleep=recorder)

    assert await pacer.wait_for_slot() == 0.0
    assert await pacer.wait_for_slot() == 0.0
    _assert_close(await pacer.wait_for_slot(), 3600.0)
    _assert_delays(recorder.delays, [3600.0])
    clock.advance(3600.0)
    assert await pacer.wait_for_slot() == 0.0


async def test_meta_read_pacer_serializes_concurrent_reads() -> None:
    clock = ManualClock()
    sleep_start_times: list[float] = []

    async def yielding_sleep(seconds: float) -> None:
        sleep_start_times.append(clock.now_utc().timestamp())
        await asyncio.sleep(0)
        clock.advance(seconds)

    pacer = MetaReadPacer(2.0, clock=clock, sleep=yielding_sleep)
    assert await pacer.wait_for_read() == 0.0

    async def waiter() -> float:
        return await pacer.wait_for_read()

    results = await asyncio.gather(waiter(), waiter())

    _assert_close(results[0], 0.5)
    _assert_close(results[1], 0.5)
    assert len(sleep_start_times) == 2
    assert sleep_start_times[1] - sleep_start_times[0] >= 0.5
    _assert_close(clock.now_utc().timestamp(), 1767225601.0)


async def test_meta_comment_pacer_serializes_concurrent_waiters() -> None:
    clock = ManualClock()
    recorder = SleepRecorder(clock)
    pacer = MetaCommentPacer(hourly_cap=1, clock=clock, sleep=recorder)
    assert await pacer.wait_for_slot() == 0.0

    async def waiter() -> float:
        return await pacer.wait_for_slot()

    results = await asyncio.gather(waiter(), waiter(), waiter())

    assert results == [3600.0, 3600.0, 3600.0]
    assert len(recorder.delays) == 3
    assert clock.now_iso() == "2026-01-01T03:00:00.000Z"


def test_pacers_reject_non_positive_limits() -> None:
    with pytest.raises(ValueError):
        MetaReadPacer(0)
    with pytest.raises(ValueError):
        MetaReadPacer(-1)
    with pytest.raises(ValueError):
        MetaCommentPacer(0)
    with pytest.raises(ValueError):
        ShopifyCostPacer(0)


async def test_sprite_task_hold_noops_without_socket(tmp_path: Path) -> None:
    missing = tmp_path / "missing.sock"
    holder = SpriteTaskHoldClient(missing)
    assert await holder.acquire_or_refresh() is None
    assert await holder.release() is None

    regular_file = tmp_path / "not-a-socket"
    regular_file.write_text("x", encoding="utf-8")
    other = SpriteTaskHoldClient(regular_file)
    assert await other.acquire_or_refresh() is None
    assert await other.release() is None


async def test_sprite_task_hold_records_put_and_delete_over_unix_socket(
    tmp_path: Path,
) -> None:
    socket_path = tmp_path / "api.sock"
    received: list[str] = []

    async def handle_request(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        buffer = b""
        while b"\r\n\r\n" not in buffer:
            chunk = await reader.read(4096)
            if not chunk:
                break
            buffer += chunk
        received.append(buffer.split(b"\r\n", 1)[0].decode("ascii"))
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_unix_server(handle_request, path=str(socket_path))
    try:
        holder = SpriteTaskHoldClient(socket_path, clock=ManualClock())
        await holder.acquire_or_refresh()
        await holder.release()
    finally:
        server.close()
        await server.wait_closed()

    assert received == [
        "PUT /v1/task-holds/tovara-outbox HTTP/1.1",
        "DELETE /v1/task-holds/tovara-outbox HTTP/1.1",
    ]


async def test_slack_adapter_posts_to_chat_post_message(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    client = SpritesGatewayClient(settings)
    expected_url = f"{_BASE}/slack/conn_slack/chat.postMessage"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(expected_url).mock(return_value=httpx.Response(200, json={"ok": True}))
        adapter = SlackGatewayAdapter(client)
        result = await adapter.post_message(
            channel="C123", text="hello", blocks=[{"type": "section"}]
        )
        assert result == {"ok": True}
        assert route.call_count == 1
        request = _route_requests(route)[0]
        assert json.loads(request.content) == {
            "channel": "C123",
            "text": "hello",
            "blocks": [{"type": "section"}],
        }
        _assert_no_auth_headers(request)
        await adapter.post_message(channel="C123", text="plain")
        assert route.call_count == 2
        plain_body = json.loads(_route_requests(route)[1].content)
        assert plain_body == {"channel": "C123", "text": "plain"}
    await client.aclose()


async def test_slack_adapter_raises_on_http_200_api_error(tmp_path: Path) -> None:
    client = SpritesGatewayClient(_settings(tmp_path))
    expected_url = f"{_BASE}/slack/conn_slack/chat.postMessage"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(expected_url).mock(
            return_value=httpx.Response(200, json={"ok": False, "error": "channel_not_found"})
        )
        adapter = SlackGatewayAdapter(client)
        with pytest.raises(GatewayTransportError) as error:
            await adapter.post_message(channel="C123", text="hello")
        assert route.call_count == 1
    assert error.value.kind == "client_4xx"
    assert error.value.status_code == 200
    assert "channel_not_found" in error.value.message
    await client.aclose()


async def test_stripe_adapter_creates_and_fetches_checkout_sessions(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    client = SpritesGatewayClient(settings)
    create_url = f"{_BASE}/stripe/conn_stripe/v1/checkout/sessions"
    fetch_url = f"{_BASE}/stripe/conn_stripe/v1/checkout/sessions/cs_123"
    with respx.mock(assert_all_called=True) as router:
        create_route = router.post(create_url).mock(
            return_value=httpx.Response(200, json={"id": "cs_123"})
        )
        fetch_route = router.get(fetch_url).mock(
            return_value=httpx.Response(200, json={"id": "cs_123", "status": "open"})
        )
        adapter = StripeGatewayAdapter(client)
        created = await adapter.create_checkout_session(
            {
                "mode": "payment",
                "line_items": [{"price": "price_123", "quantity": 1}],
                "metadata": {"store_id": "1", "plan_tier": "paid_turnkey"},
            }
        )
        assert created == {"id": "cs_123"}
        fetched = await adapter.fetch_checkout_session("cs_123")
        assert fetched == {"id": "cs_123", "status": "open"}
        create_request = _route_requests(create_route)[0]
        assert create_request.headers["content-type"].startswith(
            "application/x-www-form-urlencoded"
        )
        assert parse_qs(create_request.content.decode()) == {
            "mode": ["payment"],
            "line_items[0][price]": ["price_123"],
            "line_items[0][quantity]": ["1"],
            "metadata[store_id]": ["1"],
            "metadata[plan_tier]": ["paid_turnkey"],
        }
        _assert_no_auth_headers(create_request)
        assert fetch_route.call_count == 1
        _assert_no_auth_headers(_route_requests(fetch_route)[0])
    await client.aclose()


async def test_resend_adapter_sends_email_and_validates_recipients(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    client = SpritesGatewayClient(settings)
    expected_url = f"{_BASE}/resend/conn_resend/emails"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(expected_url).mock(
            return_value=httpx.Response(200, json={"id": "email_1"})
        )
        adapter = ResendGatewayAdapter(client)
        result = await adapter.send_email(
            sender="ops@example.com",
            recipients=("a@example.com", "b@example.com"),
            subject="Hi",
            html="<p>Hi</p>",
            text="Hi",
        )
        assert result == {"id": "email_1"}
        request = _route_requests(route)[0]
        assert json.loads(request.content) == {
            "from": "ops@example.com",
            "to": ["a@example.com", "b@example.com"],
            "subject": "Hi",
            "html": "<p>Hi</p>",
            "text": "Hi",
        }
        _assert_no_auth_headers(request)
        with pytest.raises(ValueError):
            await adapter.send_email(
                sender="ops@example.com",
                recipients=[],
                subject="No recipients",
                html="<p>x</p>",
            )
        assert route.call_count == 1
    await client.aclose()


async def test_llm_adapter_posts_chat_completion_with_optional_fields(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    client = SpritesGatewayClient(settings)
    expected_url = f"{_BASE}/llm/conn_llm/chat/completions"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(expected_url).mock(
            return_value=httpx.Response(200, json={"id": "cmpl_1"})
        )
        adapter = LlmGatewayAdapter(client)
        result = await adapter.chat_completion(
            model="gpt-x",
            messages=[{"role": "user", "content": "hi"}],
            max_tokens=120,
            timeout_seconds=3.0,
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        assert result == {"id": "cmpl_1"}
        request = _route_requests(route)[0]
        assert json.loads(request.content) == {
            "model": "gpt-x",
            "messages": [{"role": "user", "content": "hi"}],
            "max_tokens": 120,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        _assert_no_auth_headers(request)
        timeout_extension = cast(dict[str, float], request.extensions.get("timeout"))
        _assert_close(timeout_extension["read"], 3.0)
        await adapter.chat_completion(
            model="gpt-x",
            messages=[{"role": "user", "content": "next"}],
        )
        second_body = json.loads(_route_requests(route)[1].content)
        assert second_body == {
            "model": "gpt-x",
            "messages": [{"role": "user", "content": "next"}],
            "max_tokens": 800,
        }
        assert "temperature" not in second_body
        assert "response_format" not in second_body
    await client.aclose()
