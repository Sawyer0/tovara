"""FastMCP server registering the seven deterministic Tovara tools."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from services.mcp_api.events_extension import McpEventsExtension
from tovara_core.events import Sep3415EventService
from tovara_core.facade import McpCoreFacade

_INSTRUCTIONS = "Deterministic Shopify margin and Instagram sizing MCP server"


def create_mcp_server(
    facade: McpCoreFacade, event_service: Sep3415EventService | None = None
) -> FastMCP:
    """Build the FastMCP server with 7 tools and the SEP-3415 events extension."""
    mcp = FastMCP(name="tovara", instructions=_INSTRUCTIONS)

    @mcp.tool(name="sync_shopify_store")
    async def sync_shopify_store(lookback_days: int = 90) -> dict[str, Any]:
        """Sync Shopify catalog, inventory, and orders via the connector gateway."""
        return await facade.sync_shopify_store(lookback_days=lookback_days)

    @mcp.tool(name="run_margin_xray")
    async def run_margin_xray(
        refresh_sync: bool = False, emit_alert: bool = False
    ) -> dict[str, Any]:
        """Run the four deterministic Shopify margin X-Ray checks."""
        return await facade.run_margin_xray(refresh_sync=refresh_sync, emit_alert=emit_alert)

    @mcp.tool(name="extract_product_size_table")
    async def extract_product_size_table(
        product_id: str,
        raw_techpack_text: str | None = None,
        ig_media_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Parse product HTML, metafields, or techpack text into a draft size table."""
        return await facade.extract_product_size_table(
            product_id=product_id,
            raw_techpack_text=raw_techpack_text,
            ig_media_ids=ig_media_ids,
        )

    @mcp.tool(name="approve_drop_size_table")
    async def approve_drop_size_table(
        size_table_id: str,
        confirm_arm_live_ig: bool,
        fit_notes_override: str | None = None,
        ig_media_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Promote a draft size table to approved and arm live Instagram replies."""
        return await facade.approve_drop_size_table(
            size_table_id=size_table_id,
            confirm_arm_live_ig=confirm_arm_live_ig,
            fit_notes_override=fit_notes_override,
            ig_media_ids=ig_media_ids,
        )

    @mcp.tool(name="send_ig_sizing_reply")
    async def send_ig_sizing_reply(
        inquiry_id: str,
        idempotency_key: str,
        recommended_size: str,
        variant_id: str,
        cited_measurements_cm: dict[str, float],
        reply_text: str,
    ) -> dict[str, Any]:
        """Send one policy-gated Instagram sizing reply through the Meta connector."""
        return await facade.send_ig_sizing_reply(
            inquiry_id=inquiry_id,
            idempotency_key=idempotency_key,
            recommended_size=recommended_size,
            variant_id=variant_id,
            cited_measurements_cm=cited_measurements_cm,
            reply_text=reply_text,
        )

    @mcp.tool(name="escalate_ig_inquiry")
    async def escalate_ig_inquiry(inquiry_id: str, reason: str, summary: str) -> dict[str, Any]:
        """Escalate an Instagram inquiry to founder Slack and email alerts."""
        return await facade.escalate_ig_inquiry(
            inquiry_id=inquiry_id, reason=reason, summary=summary
        )

    @mcp.tool(name="set_outbound_pause")
    async def set_outbound_pause(paused: bool, reason: str) -> dict[str, Any]:
        """Toggle the outbound kill switch, incrementing session_epoch on pause."""
        return await facade.set_outbound_pause(paused=paused, reason=reason)

    service = event_service if event_service is not None else facade.event_service
    mcp.add_extension(McpEventsExtension(service))
    return mcp
