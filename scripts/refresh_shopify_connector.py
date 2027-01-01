"""Refresh the Fly Sprites Shopify custom API connector with a new Dev Dashboard token."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

import httpx

from tovara_core.redaction import redact_text

DEFAULT_SHOP_DOMAIN = "tovara-dev.myshopify.com"
DEFAULT_SHOPIFY_CLIENT_ID = "df01240ef666c55793a370d0b6832954"
DEFAULT_CONNECTOR_ID = "cAtwc6tSe-zttm2niruKcw"
DEFAULT_SPRITES_API_BASE = "https://api.sprites.dev"
DEFAULT_SPRITES_API_VERSION = "2026-12-01"
EXPECTED_SHOPIFY_SCOPES: frozenset[str] = frozenset(
    {"read_products", "read_inventory", "read_orders"}
)
REQUEST_TIMEOUT_SECONDS = 15.0


class ConnectorRefreshError(RuntimeError):
    """Raised when minting, updating, or verifying the connector token fails."""

    def __init__(self, step: str, status_code: int | None, detail: str) -> None:
        self.step = step
        self.status_code = status_code
        self.detail = detail
        status_label = f"HTTP {status_code}" if status_code is not None else "no HTTP status"
        super().__init__(f"{step} failed ({status_label}): {detail}")


@dataclass(frozen=True)
class RefreshTarget:
    """Non-secret target configuration for the scheduled refresh job."""

    shop_domain: str = DEFAULT_SHOP_DOMAIN
    shopify_client_id: str = DEFAULT_SHOPIFY_CLIENT_ID
    connector_id: str = DEFAULT_CONNECTOR_ID
    sprites_api_base: str = DEFAULT_SPRITES_API_BASE
    sprites_api_version: str = DEFAULT_SPRITES_API_VERSION
    expected_scopes: frozenset[str] = EXPECTED_SHOPIFY_SCOPES


@dataclass(frozen=True)
class RefreshCredentials:
    """In-memory credentials supplied via stdin JSON from the secret store."""

    shopify_client_secret: str
    sprites_token: str


def _scrub(text: str, secret_values: Sequence[str]) -> str:
    scrubbed = text
    for value in secret_values:
        if value:
            scrubbed = scrubbed.replace(value, "[REDACTED]")
    return redact_text(scrubbed)


def _format_response_error(response: httpx.Response, secret_values: Sequence[str]) -> str:
    try:
        payload: Any = response.json()
        raw = json.dumps(payload, sort_keys=True)
    except ValueError:
        raw = response.text.strip() or "<empty body>"
    return _scrub(raw, secret_values)


def _require_json_object(
    step: str, response: httpx.Response, secret_values: Sequence[str]
) -> dict[str, Any]:
    try:
        decoded: Any = response.json()
    except ValueError as error:
        raise ConnectorRefreshError(step, response.status_code, "invalid JSON response") from error
    if not isinstance(decoded, dict):
        detail = _format_response_error(response, secret_values)
        raise ConnectorRefreshError(step, response.status_code, detail)
    return cast(dict[str, Any], decoded)


def _sprites_headers(sprites_token: str, api_version: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {sprites_token}",
        "Content-Type": "application/json",
        "Sprites-Api-Version": api_version,
    }


def _validate_scopes(payload: dict[str, Any], expected_scopes: frozenset[str]) -> None:
    raw_scope = payload.get("scope")
    if not isinstance(raw_scope, str) or not raw_scope.strip():
        return
    granted = {item.strip() for item in raw_scope.split(",") if item.strip()}
    if not expected_scopes.issubset(granted):
        missing = ", ".join(sorted(expected_scopes - granted))
        raise ConnectorRefreshError(
            "mint_shopify_token", 200, f"missing expected scopes: {missing}"
        )


async def _mint_shopify_token(
    client: httpx.AsyncClient,
    target: RefreshTarget,
    credentials: RefreshCredentials,
    secret_values: list[str],
) -> tuple[str, str | None]:
    token_url = f"https://{target.shop_domain.strip('/')}/admin/oauth/access_token"
    try:
        response = await client.post(
            token_url,
            data={
                "grant_type": "client_credentials",
                "client_id": target.shopify_client_id,
                "client_secret": credentials.shopify_client_secret,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as error:
        raise ConnectorRefreshError(
            "mint_shopify_token", None, _scrub(str(error), secret_values)
        ) from error
    if response.status_code < 200 or response.status_code >= 300:
        raise ConnectorRefreshError(
            "mint_shopify_token",
            response.status_code,
            _format_response_error(response, secret_values),
        )
    payload = _require_json_object("mint_shopify_token", response, secret_values)
    raw_token = payload.get("access_token")
    if not isinstance(raw_token, str) or not raw_token.strip():
        raise ConnectorRefreshError(
            "mint_shopify_token", response.status_code, "response missing access_token"
        )
    access_token = raw_token.strip()
    secret_values.append(access_token)
    _validate_scopes(payload, target.expected_scopes)
    raw_scope = payload.get("scope")
    return access_token, raw_scope if isinstance(raw_scope, str) else None


async def _update_sprites_connector(
    client: httpx.AsyncClient,
    target: RefreshTarget,
    credentials: RefreshCredentials,
    access_token: str,
    secret_values: Sequence[str],
) -> None:
    update_url = (
        f"{target.sprites_api_base.rstrip('/')}"
        f"/v1/oauth/connections/custom_api/{target.connector_id}"
    )
    try:
        response = await client.put(
            update_url,
            headers=_sprites_headers(credentials.sprites_token, target.sprites_api_version),
            json={"access_token": access_token},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as error:
        raise ConnectorRefreshError(
            "update_sprites_connector", None, _scrub(str(error), secret_values)
        ) from error
    if response.status_code < 200 or response.status_code >= 300:
        raise ConnectorRefreshError(
            "update_sprites_connector",
            response.status_code,
            _format_response_error(response, secret_values),
        )


async def _verify_sprites_connector(
    client: httpx.AsyncClient,
    target: RefreshTarget,
    credentials: RefreshCredentials,
    secret_values: Sequence[str],
) -> None:
    test_url = f"{target.sprites_api_base.rstrip('/')}/v1/oauth/connections/custom_api/test"
    try:
        response = await client.post(
            test_url,
            headers=_sprites_headers(credentials.sprites_token, target.sprites_api_version),
            json={"connection_id": target.connector_id},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as error:
        raise ConnectorRefreshError(
            "verify_sprites_connector", None, _scrub(str(error), secret_values)
        ) from error
    if response.status_code != 200:
        raise ConnectorRefreshError(
            "verify_sprites_connector",
            response.status_code,
            _format_response_error(response, secret_values),
        )
    payload = _require_json_object("verify_sprites_connector", response, secret_values)
    result = payload.get("result")
    status = cast(dict[str, Any], result).get("status") if isinstance(result, dict) else None
    if status != "ok":
        raise ConnectorRefreshError(
            "verify_sprites_connector",
            response.status_code,
            _format_response_error(response, secret_values),
        )


async def refresh_shopify_connector(
    target: RefreshTarget,
    credentials: RefreshCredentials,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Mint a Shopify client-credentials token, update the Fly connector, and verify it."""
    secret_values = [credentials.shopify_client_secret, credentials.sprites_token]
    try:
        async with httpx.AsyncClient(transport=transport, follow_redirects=False) as client:
            access_token, scope = await _mint_shopify_token(
                client, target, credentials, secret_values
            )
            try:
                await _update_sprites_connector(
                    client, target, credentials, access_token, secret_values
                )
            finally:
                del access_token
            await _verify_sprites_connector(client, target, credentials, secret_values)
        return {
            "ok": True,
            "shop_domain": target.shop_domain,
            "connector_id": target.connector_id,
            "scope": scope,
            "test_status": "ok",
        }
    finally:
        secret_values.clear()


def _read_credentials_from_stdin() -> RefreshCredentials:
    raw_input = sys.stdin.read()
    try:
        decoded: Any = json.loads(raw_input)
    except json.JSONDecodeError as error:
        raise ValueError("Expected JSON object on stdin with required credentials") from error
    if not isinstance(decoded, dict):
        raise ValueError("Expected JSON object on stdin with required credentials")
    mapping = cast(dict[str, Any], decoded)
    client_secret = mapping.get("shopify_client_secret")
    sprites_token = mapping.get("sprites_token")
    if not isinstance(client_secret, str) or not client_secret.strip():
        raise ValueError("SHOPIFY_CLIENT_SECRET is missing or empty")
    if not isinstance(sprites_token, str) or not sprites_token.strip():
        raise ValueError("SPRITES_TOKEN is missing or empty")
    return RefreshCredentials(
        shopify_client_secret=client_secret.strip(),
        sprites_token=sprites_token.strip(),
    )


def _parse_args(argv: Sequence[str] | None) -> RefreshTarget:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shop-domain", default=DEFAULT_SHOP_DOMAIN)
    parser.add_argument("--shopify-client-id", default=DEFAULT_SHOPIFY_CLIENT_ID)
    parser.add_argument("--connector-id", default=DEFAULT_CONNECTOR_ID)
    parser.add_argument("--sprites-api-base", default=DEFAULT_SPRITES_API_BASE)
    parser.add_argument("--sprites-api-version", default=DEFAULT_SPRITES_API_VERSION)
    args = parser.parse_args(argv)
    return RefreshTarget(
        shop_domain=args.shop_domain,
        shopify_client_id=args.shopify_client_id,
        connector_id=args.connector_id,
        sprites_api_base=args.sprites_api_base,
        sprites_api_version=args.sprites_api_version,
    )


def main(argv: Sequence[str] | None = None) -> int:
    target = _parse_args(argv)
    try:
        credentials = _read_credentials_from_stdin()
        summary = asyncio.run(refresh_shopify_connector(target, credentials))
    except (ValueError, ConnectorRefreshError) as error:
        print(json.dumps({"ok": False, "error": str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
