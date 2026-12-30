"""Meta Graph Gateway adapter with read and comment-reply pacing."""

from __future__ import annotations

from typing import Any

from tovara_core.gateway.client import SpritesGatewayClient
from tovara_core.gateway.pacers import MetaCommentPacer, MetaReadPacer


class MetaGatewayAdapter:
    """Fetch Meta resources and send reply messages through the gateway."""

    def __init__(
        self,
        client: SpritesGatewayClient,
        *,
        api_version: str | None = None,
        ig_user_id: str | None = None,
        read_pacer: MetaReadPacer | None = None,
        comment_pacer: MetaCommentPacer | None = None,
    ) -> None:
        self._client = client
        self._api_version = (
            api_version if api_version is not None else client.settings.meta_graph_api_version
        )
        self._ig_user_id = ig_user_id
        self._read_pacer = (
            read_pacer
            if read_pacer is not None
            else MetaReadPacer(client.settings.meta_read_rps, clock=client.clock)
        )
        self._comment_pacer = (
            comment_pacer
            if comment_pacer is not None
            else MetaCommentPacer(
                client.settings.meta_comment_hourly_cap,
                clock=client.clock,
            )
        )

    def _resolve_ig_user_id(self, explicit: str | None) -> str:
        resolved = explicit if explicit is not None else self._ig_user_id
        if not resolved:
            raise ValueError("ig_user_id is required")
        return resolved

    async def fetch_comment(self, comment_id: str) -> dict[str, Any]:
        """Fetch a comment's canonical fields with read pacing."""
        await self._read_pacer.wait_for_read()
        return await self._client.request_json(
            "meta",
            f"{self._api_version}/{comment_id}?fields=id,text,from,media,timestamp",
        )

    async def fetch_message(self, message_id: str) -> dict[str, Any]:
        """Fetch a message's canonical fields with read pacing."""
        await self._read_pacer.wait_for_read()
        return await self._client.request_json(
            "meta",
            f"{self._api_version}/{message_id}?fields=id,message,from,created_time",
        )

    async def send_private_reply(
        self,
        comment_id: str,
        text: str,
        *,
        ig_user_id: str | None = None,
    ) -> dict[str, Any]:
        """Send a comment private reply with hourly pacing and zero post-connect retries."""
        resolved_ig_user_id = self._resolve_ig_user_id(ig_user_id)
        await self._comment_pacer.wait_for_slot()
        return await self._client.request_json(
            "meta",
            f"{self._api_version}/{resolved_ig_user_id}/messages",
            method="POST",
            json_body={
                "recipient": {"comment_id": comment_id},
                "message": {"text": text},
            },
            retry_post_connect=False,
        )

    async def seed_sandbox_comment(
        self,
        *,
        comment_id: str,
        text: str,
        media_id: str = "media_drop_1",
        from_id: str = "igsid_drop_rush_1",
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        """Seed a simulated comment through the Meta connector sandbox endpoint."""
        return await self._client.request_json(
            "meta",
            "mock/seed/comment",
            method="POST",
            json_body={
                "comment_id": comment_id,
                "text": text,
                "media_id": media_id,
                "from_id": from_id,
                "timestamp": timestamp,
            },
            retry_post_connect=False,
        )

    async def send_dm_reply(
        self,
        recipient_igsid: str,
        text: str,
        *,
        ig_user_id: str | None = None,
    ) -> dict[str, Any]:
        """Send a direct message reply with zero post-connect retries."""
        resolved_ig_user_id = self._resolve_ig_user_id(ig_user_id)
        return await self._client.request_json(
            "meta",
            f"{self._api_version}/{resolved_ig_user_id}/messages",
            method="POST",
            json_body={
                "recipient": {"id": recipient_igsid},
                "message": {"text": text},
            },
            retry_post_connect=False,
        )
