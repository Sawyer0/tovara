"""Resend transactional email Gateway adapter."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from tovara_core.gateway.client import SpritesGatewayClient


class ResendGatewayAdapter:
    """Send transactional email through the gateway."""

    def __init__(self, client: SpritesGatewayClient) -> None:
        self._client = client

    async def send_email(
        self,
        *,
        sender: str,
        recipients: Sequence[str],
        subject: str,
        html: str,
        text: str | None = None,
    ) -> dict[str, Any]:
        """Send an email with at least one recipient."""
        recipient_list = list(recipients)
        if not recipient_list:
            raise ValueError("recipients must not be empty")
        body: dict[str, Any] = {
            "from": sender,
            "to": recipient_list,
            "subject": subject,
            "html": html,
        }
        if text is not None:
            body["text"] = text
        return await self._client.request_json(
            "resend",
            "emails",
            method="POST",
            json_body=body,
        )
