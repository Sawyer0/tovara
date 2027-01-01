"""Zero-secret HTTP client for the Fly Sprites Connector Gateway."""

from __future__ import annotations

import asyncio
import math
import random
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, cast

import httpx

from tovara_core.clock import Clock, UtcClock
from tovara_core.gateway.errors import GatewayTransportError
from tovara_core.gateway.pacers import SleepFn
from tovara_core.settings import ConnectorBinding, TovaraSettings

_FORBIDDEN_AUTH_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "x-shopify-access-token",
        "x-api-key",
        "cookie",
    }
)


def _sanitize_headers(headers: dict[str, str] | None) -> dict[str, str]:
    if headers is None:
        return {}
    return {
        name: value
        for name, value in headers.items()
        if name.lower() not in _FORBIDDEN_AUTH_HEADERS
    }


def _parse_retry_after(raw_header: str | None) -> float | None:
    if raw_header is None:
        return None
    try:
        seconds = float(raw_header.strip())
    except ValueError:
        return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return seconds


class SpritesGatewayClient:
    """Route third-party egress through ``{gateway_base_url}/{provider}/{connection}``.

    Retry backoff for attempt index ``n`` is
    ``min(max_backoff_seconds, base_backoff_seconds * 2 ** n) * (0.5 + random_value())``.
    """

    def __init__(
        self,
        settings: TovaraSettings,
        *,
        clock: Clock | None = None,
        http_client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        connector_ids: Mapping[str, str] | None = None,
        max_attempts: int = 4,
        base_backoff_seconds: float = 0.25,
        max_backoff_seconds: float = 8.0,
        max_retry_after_seconds: float = 30.0,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        random_value: Callable[[], float] | None = None,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if not math.isfinite(max_retry_after_seconds) or max_retry_after_seconds <= 0:
            raise ValueError("max_retry_after_seconds must be a positive finite number")
        self._settings = settings
        self._clock: Clock = clock if clock is not None else UtcClock()
        self._connector_ids = dict(connector_ids) if connector_ids is not None else None
        self._max_attempts = max_attempts
        self._base_backoff_seconds = base_backoff_seconds
        self._max_backoff_seconds = max_backoff_seconds
        self._max_retry_after_seconds = max_retry_after_seconds
        self._sleep: SleepFn = sleep if sleep is not None else asyncio.sleep
        self._random_value = random_value if random_value is not None else random.random
        self._owns_http_client = http_client is None
        self._http_client = (
            http_client
            if http_client is not None
            else httpx.AsyncClient(transport=transport, follow_redirects=False)
        )

    @property
    def settings(self) -> TovaraSettings:
        """Return the validated settings this client was built with."""
        return self._settings

    @property
    def clock(self) -> Clock:
        """Return the injected UTC clock."""
        return self._clock

    async def aclose(self) -> None:
        """Close the internally owned HTTP client; leave injected clients open."""
        if self._owns_http_client:
            await self._http_client.aclose()

    def _resolve_override_binding(self, service: str) -> tuple[str, str] | None:
        if self._connector_ids is None:
            return None
        connection_id = self._connector_ids.get(service, "").strip()
        if not connection_id:
            legacy_provider = self._settings.stripe_provider
            legacy_id = self._connector_ids.get(legacy_provider, "").strip()
            if service != "stripe" or legacy_provider == "stripe" or not legacy_id:
                raise ValueError(f"Missing connector binding for service {service!r}")
            return legacy_provider, legacy_id
        if service != "stripe":
            return service, connection_id
        binding = self._settings.connector_bindings.get(service)
        provider = binding.provider if binding is not None else self._settings.stripe_provider
        return provider, connection_id

    def resolve_binding(self, service: str) -> tuple[str, str]:
        """Resolve a logical service to its gateway provider and connection ID."""
        normalized_service = service.strip()
        if not normalized_service:
            raise ValueError("Service must be non-empty")
        override = self._resolve_override_binding(normalized_service)
        if override is not None:
            return override
        binding = self._settings.connector_bindings.get(normalized_service)
        if binding is None and normalized_service == "stripe":
            legacy_provider = self._settings.stripe_provider
            legacy_id = self._settings.connector_ids.get(legacy_provider, "").strip()
            if legacy_provider != "stripe" and legacy_id:
                binding = ConnectorBinding(provider=legacy_provider, connection_id=legacy_id)
        if binding is None:
            connection_id = self._settings.connector_ids.get(normalized_service, "").strip()
            if connection_id:
                binding = ConnectorBinding(provider=normalized_service, connection_id=connection_id)
        if binding is None:
            raise ValueError(f"Missing connector binding for service {normalized_service!r}")
        return binding.provider.strip(), binding.connection_id.strip()

    def _build_url(self, provider: str, path: str) -> str:
        normalized_provider = provider.strip().strip("/")
        gateway_provider, connection_id = self.resolve_binding(normalized_provider)
        gateway_provider = gateway_provider.strip().strip("/")
        if not gateway_provider:
            raise ValueError("Gateway provider must be non-empty")
        base = self._settings.gateway_base_url.rstrip("/")
        suffix = path.lstrip("/")
        return f"{base}/{gateway_provider}/{connection_id}/{suffix}"

    async def _perform_attempt(
        self,
        url: str,
        *,
        method: str,
        json_body: Any,
        headers: dict[str, str],
        timeout_seconds: float,
        form_body: Any = None,
    ) -> tuple[dict[str, Any] | None, GatewayTransportError | None, float | None]:
        try:
            response = await self._http_client.request(
                method,
                url,
                json=json_body if form_body is None else None,
                data=form_body,
                headers=headers,
                timeout=timeout_seconds,
            )
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
            message = f"Gateway connection failed: {error}"
            return None, GatewayTransportError("pre_connect", None, message), None
        except httpx.TimeoutException as error:
            message = f"Gateway request timed out: {error}"
            return None, GatewayTransportError("timeout", None, message), None
        except httpx.HTTPError as error:
            message = f"Gateway post-connect transport error: {error}"
            return None, GatewayTransportError("post_connect_5xx", None, message), None

        status = response.status_code
        if status == 429:
            retry_after = _parse_retry_after(response.headers.get("retry-after"))
            message = "Gateway rate limit exceeded"
            return None, GatewayTransportError("rate_limited", status, message), retry_after
        if status >= 500:
            message = f"Gateway returned status {status}"
            return None, GatewayTransportError("post_connect_5xx", status, message), None
        if status < 200 or status >= 300:
            message = f"Gateway returned status {status}"
            return None, GatewayTransportError("client_4xx", status, message), None
        try:
            parsed = response.json()
        except ValueError:
            message = "Invalid JSON response"
            return None, GatewayTransportError("post_connect_5xx", status, message), None
        if not isinstance(parsed, dict):
            message = "Invalid JSON response"
            return None, GatewayTransportError("post_connect_5xx", status, message), None
        return cast(dict[str, Any], parsed), None, None

    async def request_json(
        self,
        provider: str,
        path: str,
        *,
        method: str = "GET",
        json_body: Any = None,
        headers: dict[str, str] | None = None,
        timeout_seconds: float = 10.0,
        retry_post_connect: bool = True,
        form_body: Any = None,
    ) -> dict[str, Any]:
        """Send a request through the gateway and return the parsed JSON object."""
        url = self._build_url(provider, path)
        clean_headers = _sanitize_headers(headers)
        normalized_method = method.upper()
        last_error: GatewayTransportError | None = None
        for attempt_index in range(self._max_attempts):
            payload, error, retry_after = await self._perform_attempt(
                url,
                method=normalized_method,
                json_body=json_body,
                headers=clean_headers,
                timeout_seconds=timeout_seconds,
                form_body=form_body,
            )
            if error is None:
                assert payload is not None
                return payload
            last_error = error
            retryable = error.kind in {"pre_connect", "rate_limited"} or (
                retry_post_connect and error.kind in {"timeout", "post_connect_5xx"}
            )
            if not retryable or attempt_index == self._max_attempts - 1:
                raise error
            backoff = min(
                self._max_backoff_seconds,
                self._base_backoff_seconds * (2**attempt_index),
            )
            delay = backoff * (0.5 + self._random_value())
            if retry_after is not None:
                delay = max(delay, min(retry_after, self._max_retry_after_seconds))
            await self._sleep(delay)
        assert last_error is not None
        raise last_error
