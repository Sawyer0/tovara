"""Event-driven SQLite outbox runner with task holds and dead-man failover."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable
from typing import Any

import httpx

from tovara_core.clock import Clock
from tovara_core.events.outbox_dispatch import dispatch_outbox_job
from tovara_core.events.outbox_store import (
    ERROR_MAX_LENGTH,
    HOLD_REFRESH_SECONDS,
    claim_due_job,
    complete_job,
    count_active_jobs,
    fail_job,
)
from tovara_core.events.sep3415_service import (
    Sep3415EventService,
    enqueue_pending_subscription_deliveries,
)
from tovara_core.events.turnkey_port import TurnkeyEventConsumer
from tovara_core.gateway import (
    MetaGatewayAdapter,
    ResendGatewayAdapter,
    ShopifyGatewayAdapter,
    SlackGatewayAdapter,
    SpritesGatewayClient,
    SpriteTaskHoldClient,
    StripeGatewayAdapter,
)
from tovara_core.gateway.klaviyo_adapter import KlaviyoGatewayAdapter
from tovara_core.redaction import redact_text
from tovara_core.settings import TovaraSettings
from tovara_core.storage import OutboxJobRecord

_CLAIMED_JOB_KINDS = {
    "debounce_flush": True,
    "deadman_check": True,
    "deliver_mcp_webhook": True,
    "shopify_fetch_verify": True,
    "meta_fetch_verify": True,
    "stripe_fetch_verify": True,
    "weekly_xray": True,
    "turnkey_dispatch": True,
    "klaviyo_sync": True,
}


class OutboxRunner:
    """Claim and execute due outbox jobs while maintaining Sprite task holds."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        settings: TovaraSettings,
        clock: Clock,
        *,
        gateway_client: SpritesGatewayClient | None = None,
        http_transport: httpx.AsyncBaseTransport | None = None,
        event_service: Sep3415EventService | None = None,
        task_hold_client: SpriteTaskHoldClient | None = None,
        shopify_adapter: ShopifyGatewayAdapter | None = None,
        meta_adapter: MetaGatewayAdapter | None = None,
        stripe_adapter: StripeGatewayAdapter | None = None,
        slack_adapter: SlackGatewayAdapter | None = None,
        resend_adapter: ResendGatewayAdapter | None = None,
        klaviyo_adapter: KlaviyoGatewayAdapter | None = None,
        facade: Any | None = None,
        resolver: Callable[..., list[Any]] | None = None,
        turnkey_consumer: TurnkeyEventConsumer | None = None,
    ) -> None:
        self._conn = conn
        self._settings = settings
        self._clock = clock
        self._resolver = resolver
        self._facade = facade
        self._turnkey_consumer = turnkey_consumer
        self._owns_gateway = gateway_client is None
        self._gateway_client = (
            gateway_client
            if gateway_client is not None
            else SpritesGatewayClient(settings, clock=clock, transport=http_transport)
        )
        self._shopify_adapter = (
            shopify_adapter
            if shopify_adapter is not None
            else ShopifyGatewayAdapter(self._gateway_client)
        )
        self._meta_adapter = (
            meta_adapter if meta_adapter is not None else MetaGatewayAdapter(self._gateway_client)
        )
        self._stripe_adapter = (
            stripe_adapter
            if stripe_adapter is not None
            else StripeGatewayAdapter(self._gateway_client)
        )
        self._slack_adapter = (
            slack_adapter
            if slack_adapter is not None
            else SlackGatewayAdapter(self._gateway_client)
        )
        self._resend_adapter = (
            resend_adapter
            if resend_adapter is not None
            else ResendGatewayAdapter(self._gateway_client)
        )
        self._klaviyo_adapter = (
            klaviyo_adapter
            if klaviyo_adapter is not None
            else KlaviyoGatewayAdapter(self._gateway_client)
        )
        self._owns_event_service = event_service is None
        self._event_service = (
            event_service
            if event_service is not None
            else Sep3415EventService(
                conn,
                settings,
                clock,
                http_transport=http_transport,
                resolver=resolver,
            )
        )
        self._task_hold = (
            task_hold_client
            if task_hold_client is not None
            else SpriteTaskHoldClient(settings.sprite_task_socket_path, clock=clock)
        )
        self._wake = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stopping = False

    async def aclose(self) -> None:
        """Close owned transport clients."""
        if self._owns_event_service:
            await self._event_service.aclose()
        if self._owns_gateway:
            await self._gateway_client.aclose()

    def notify(self) -> None:
        """Wake the event-driven loop so newly enqueued work is claimed promptly."""
        if self._loop is None or not self._loop.is_running():
            self._wake.set()
            return
        self._loop.call_soon_threadsafe(self._wake.set)

    def stop(self) -> None:
        """Request a clean exit from ``run_forever``."""
        self._stopping = True
        self._wake.set()

    async def run_once(self) -> bool:
        """Sync pending subscription deliveries then process one due outbox job."""
        await asyncio.to_thread(enqueue_pending_subscription_deliveries, self._conn, self._clock)
        job = await asyncio.to_thread(claim_due_job, self._conn, self._clock)
        if job is None:
            return False
        try:
            await self._dispatch_job(job)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            redacted = redact_text(str(error))[:ERROR_MAX_LENGTH]
            await asyncio.to_thread(fail_job, self._conn, job.job_id, redacted, self._clock)
            return True
        await asyncio.to_thread(complete_job, self._conn, job.job_id)
        return True

    async def drain(self) -> int:
        """Process all currently due jobs and manage the Sprite task hold."""
        processed = 0
        while True:
            active = await asyncio.to_thread(count_active_jobs, self._conn)
            if active > 0:
                await self._task_hold.acquire_or_refresh()
            did_work = await self.run_once()
            if did_work:
                processed += 1
                continue
            remaining = await asyncio.to_thread(count_active_jobs, self._conn)
            if remaining == 0:
                await self._task_hold.release()
            break
        return processed

    async def process_due_jobs(self) -> int:
        """Alias for ``drain`` used by webhook ingress and lifespan callers."""
        return await self.drain()

    async def run_forever(self) -> None:
        """Drain due jobs and wait on the wake event or a bounded hold heartbeat."""
        self._loop = asyncio.get_running_loop()
        while not self._stopping:
            self._wake.clear()
            await self.drain()
            if self._stopping:
                break
            active = await asyncio.to_thread(count_active_jobs, self._conn)
            timeout = HOLD_REFRESH_SECONDS if active > 0 else None
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=timeout)
            except TimeoutError:
                continue

    async def _dispatch_job(self, job: OutboxJobRecord) -> None:
        if job.kind not in _CLAIMED_JOB_KINDS:
            raise ValueError(f"unsupported outbox job kind: {job.kind!r}")
        await dispatch_outbox_job(
            job=job,
            conn=self._conn,
            settings=self._settings,
            clock=self._clock,
            event_service=self._event_service,
            resolver=self._resolver,
            facade=self._facade,
            shopify_adapter=self._shopify_adapter,
            meta_adapter=self._meta_adapter,
            stripe_adapter=self._stripe_adapter,
            slack_adapter=self._slack_adapter,
            resend_adapter=self._resend_adapter,
            klaviyo_adapter=self._klaviyo_adapter,
            turnkey_consumer=self._turnkey_consumer,
        )
