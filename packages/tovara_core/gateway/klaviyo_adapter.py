"""Klaviyo profile and event operations through the Sprites Gateway."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import quote

from tovara_core.gateway.client import SpritesGatewayClient


class KlaviyoGatewayAdapter:
    """Send Klaviyo API requests without holding provider credentials locally."""

    def __init__(self, client: SpritesGatewayClient) -> None:
        self._client = client

    def is_configured(self) -> bool:
        """Return whether the optional Klaviyo connector is bound."""
        return self._client.has_binding("klaviyo")

    def _headers(self) -> dict[str, str]:
        return {
            "revision": self._client.settings.klaviyo_api_revision,
            "accept": "application/vnd.api+json",
            "content-type": "application/vnd.api+json",
        }

    async def upsert_profile(
        self, *, external_id: str, properties: Mapping[str, Any]
    ) -> str | None:
        """Import or update a profile by its non-PII external identifier."""
        response = await self._client.request_json(
            "klaviyo",
            "api/profile-import/",
            method="POST",
            headers=self._headers(),
            json_body={
                "data": {
                    "type": "profile",
                    "attributes": {
                        "external_id": external_id,
                        "properties": dict(properties),
                    },
                }
            },
        )
        raw_data = response.get("data")
        if not isinstance(raw_data, dict):
            return None
        data = cast(Mapping[str, Any], raw_data)
        profile_id = data.get("id")
        return profile_id if isinstance(profile_id, str) and profile_id else None

    async def add_profile_to_list(self, *, list_id: str, profile_id: str) -> None:
        """Add a Klaviyo profile to a configured list."""
        encoded_list = quote(list_id.strip(), safe="")
        await self._client.request_json(
            "klaviyo",
            f"api/lists/{encoded_list}/relationships/profiles/",
            method="POST",
            headers=self._headers(),
            json_body={"data": [{"type": "profile", "id": profile_id}]},
        )

    async def track_event(
        self,
        *,
        metric_name: str,
        external_id: str,
        unique_id: str,
        occurred_at_utc: str,
        properties: Mapping[str, Any],
        value: float | None = None,
    ) -> None:
        """Submit a deterministic event keyed by a non-PII external ID."""
        attributes: dict[str, Any] = {
            "metric": {"data": {"type": "metric", "attributes": {"name": metric_name}}},
            "profile": {
                "data": {
                    "type": "profile",
                    "attributes": {"external_id": external_id},
                }
            },
            "unique_id": unique_id,
            "time": occurred_at_utc,
            "properties": dict(properties),
        }
        if value is not None:
            attributes["value"] = value
        await self._client.request_json(
            "klaviyo",
            "api/events/",
            method="POST",
            headers=self._headers(),
            json_body={"data": {"type": "event", "attributes": attributes}},
        )
