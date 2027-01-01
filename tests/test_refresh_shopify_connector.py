"""Unit tests for the scheduled Shopify-to-Fly-Sprites token refresh job."""

from __future__ import annotations

import io
import json
from urllib.parse import parse_qs

import httpx
import pytest
from scripts.refresh_shopify_connector import (
    ConnectorRefreshError,
    RefreshCredentials,
    RefreshTarget,
    main,
    refresh_shopify_connector,
)

_FIXTURE_CLIENT_VALUE = "fixture-client-value-9988"
_FIXTURE_SPRITES_VALUE = "fixture-sprites-value-7766"
_FIXTURE_MINTED_VALUE = "fixture-minted-value-5544"


def _credentials() -> RefreshCredentials:
    return RefreshCredentials(
        shopify_client_secret=_FIXTURE_CLIENT_VALUE,
        sprites_token=_FIXTURE_SPRITES_VALUE,
    )


async def test_refresh_mints_updates_and_verifies_without_scope_param() -> None:
    seen: list[httpx.Request] = []

    def route(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/admin/oauth/access_token":
            assert request.headers["content-type"] == "application/x-www-form-urlencoded"
            form = parse_qs(request.content.decode("utf-8"))
            assert form == {
                "grant_type": ["client_credentials"],
                "client_id": ["df01240ef666c55793a370d0b6832954"],
                "client_secret": [_FIXTURE_CLIENT_VALUE],
            }
            assert "scope" not in form
            return httpx.Response(
                200,
                json={
                    "access_token": _FIXTURE_MINTED_VALUE,
                    "scope": "read_products,read_inventory,read_orders",
                    "expires_in": 86399,
                },
            )
        if request.method == "PUT" and request.url.path.endswith("/cAtwc6tSe-zttm2niruKcw"):
            assert request.headers["authorization"] == f"Bearer {_FIXTURE_SPRITES_VALUE}"
            assert request.headers["sprites-api-version"] == "2026-12-01"
            assert json.loads(request.content) == {"access_token": _FIXTURE_MINTED_VALUE}
            return httpx.Response(200, json={"id": "cAtwc6tSe-zttm2niruKcw"})
        if request.method == "POST" and request.url.path.endswith("/custom_api/test"):
            assert request.headers["authorization"] == f"Bearer {_FIXTURE_SPRITES_VALUE}"
            assert request.headers["sprites-api-version"] == "2026-12-01"
            assert json.loads(request.content) == {"connection_id": "cAtwc6tSe-zttm2niruKcw"}
            return httpx.Response(200, json={"result": {"status": "ok"}})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    summary = await refresh_shopify_connector(
        RefreshTarget(),
        _credentials(),
        transport=httpx.MockTransport(route),
    )

    assert len(seen) == 3
    assert summary == {
        "ok": True,
        "shop_domain": "tovara-dev.myshopify.com",
        "connector_id": "cAtwc6tSe-zttm2niruKcw",
        "scope": "read_products,read_inventory,read_orders",
        "test_status": "ok",
    }
    serialized = json.dumps(summary)
    assert _FIXTURE_MINTED_VALUE not in serialized
    assert _FIXTURE_CLIENT_VALUE not in serialized
    assert _FIXTURE_SPRITES_VALUE not in serialized


async def test_refresh_redacts_secrets_on_failure() -> None:
    def route(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/admin/oauth/access_token":
            return httpx.Response(
                200,
                json={
                    "access_token": _FIXTURE_MINTED_VALUE,
                    "scope": "read_products,read_inventory,read_orders",
                },
            )
        if request.method == "PUT":
            detail = (
                f"rejected {_FIXTURE_MINTED_VALUE} for "
                f"{_FIXTURE_SPRITES_VALUE} ({_FIXTURE_CLIENT_VALUE})"
            )
            return httpx.Response(401, json={"error": detail})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    with pytest.raises(ConnectorRefreshError) as caught:
        await refresh_shopify_connector(
            RefreshTarget(),
            _credentials(),
            transport=httpx.MockTransport(route),
        )

    message = str(caught.value)
    assert "401" in message
    assert _FIXTURE_MINTED_VALUE not in message
    assert _FIXTURE_SPRITES_VALUE not in message
    assert _FIXTURE_CLIENT_VALUE not in message
    assert "[REDACTED]" in message


async def test_refresh_fails_loudly_when_verify_status_not_ok() -> None:
    def route(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/admin/oauth/access_token":
            return httpx.Response(
                200,
                json={
                    "access_token": _FIXTURE_MINTED_VALUE,
                    "scope": "read_products,read_inventory,read_orders",
                },
            )
        if request.method == "PUT":
            return httpx.Response(200, json={"id": "cAtwc6tSe-zttm2niruKcw"})
        return httpx.Response(
            200, json={"result": {"status": "error", "detail": _FIXTURE_MINTED_VALUE}}
        )

    with pytest.raises(ConnectorRefreshError) as caught:
        await refresh_shopify_connector(
            RefreshTarget(),
            _credentials(),
            transport=httpx.MockTransport(route),
        )

    assert "verify_sprites_connector" in str(caught.value)
    assert _FIXTURE_MINTED_VALUE not in str(caught.value)


async def test_refresh_fails_when_expected_scope_missing() -> None:
    def route(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"access_token": _FIXTURE_MINTED_VALUE, "scope": "read_products"},
        )

    with pytest.raises(ConnectorRefreshError, match="read_inventory, read_orders"):
        await refresh_shopify_connector(
            RefreshTarget(),
            _credentials(),
            transport=httpx.MockTransport(route),
        )


def test_cli_rejects_missing_secrets_from_stdin(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO('{"shopify_client_secret": ""}'))
    exit_code = main([])
    assert exit_code == 1
    payload = json.loads(capsys.readouterr().err)
    assert payload["ok"] is False
    assert "SHOPIFY_CLIENT_SECRET" in payload["error"]
