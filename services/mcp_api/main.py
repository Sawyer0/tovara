"""FastAPI composition root for the Tovara Sprite MCP + webhook server."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager, suppress

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from services.mcp_api.auth import verify_bearer_authorization
from services.mcp_api.connect_routes import router as connect_router
from services.mcp_api.mcp_server import create_mcp_server
from services.mcp_api.webhook_routes import router as webhook_router
from tovara_core.clock import Clock, UtcClock
from tovara_core.events import OutboxRunner, Sep3415EventService
from tovara_core.events.turnkey_port import TurnkeyEventConsumer
from tovara_core.facade import McpCoreFacade
from tovara_core.settings import TovaraSettings, load_settings
from tovara_core.storage import (
    StoreConfigRecord,
    StoreConfigRepository,
    initialize_schema,
    open_sqlite,
)


def _load_store_config(conn: sqlite3.Connection) -> StoreConfigRecord:
    return StoreConfigRepository(conn).get()


def _is_mcp_path(path: str) -> bool:
    return path == "/mcp" or path.startswith("/mcp/")


def create_sprite_app(
    settings: TovaraSettings | None = None,
    clock: Clock | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
    turnkey_consumer_factory: Callable[[McpCoreFacade], TurnkeyEventConsumer] | None = None,
) -> FastAPI:
    """Construct the single-Sprite FastAPI app with MCP, webhooks, and outbox."""
    resolved_settings = settings if settings is not None else load_settings()
    resolved_clock: Clock = clock if clock is not None else UtcClock()
    resolved_settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = open_sqlite(resolved_settings.data_dir / "tovara.sqlite")
    initialize_schema(conn, resolved_clock, settings=resolved_settings)
    runner_holder: list[OutboxRunner] = []
    event_service = Sep3415EventService(
        conn,
        resolved_settings,
        resolved_clock,
        http_transport=http_transport,
        on_event_emitted=lambda: runner_holder[0].notify() if runner_holder else None,
    )
    facade = McpCoreFacade(
        conn,
        resolved_settings,
        resolved_clock,
        http_transport=http_transport,
        event_service=event_service,
    )
    turnkey_consumer = (
        turnkey_consumer_factory(facade) if turnkey_consumer_factory is not None else None
    )
    runner = OutboxRunner(
        conn,
        resolved_settings,
        resolved_clock,
        http_transport=http_transport,
        event_service=event_service,
        facade=facade,
        turnkey_consumer=turnkey_consumer,
    )
    runner_holder.append(runner)
    mcp = create_mcp_server(facade, event_service)
    mcp_http_app = mcp.http_app(path="/mcp", stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(mcp_http_app.lifespan(_app))
            runner_task = asyncio.create_task(runner.run_forever())
            try:
                yield
            finally:
                runner.stop()
                runner_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await runner_task
                await runner.aclose()
                if turnkey_consumer is not None:
                    await turnkey_consumer.aclose()
                await facade.aclose()
                await event_service.aclose()
                await asyncio.to_thread(conn.close)

    app = FastAPI(title="Tovara Sprite MCP Server", lifespan=lifespan)
    app.state.conn = conn
    app.state.settings = resolved_settings
    app.state.clock = resolved_clock
    app.state.http_transport = http_transport
    app.state.event_service = event_service
    app.state.facade = facade
    app.state.runner = runner
    app.state.turnkey_consumer = turnkey_consumer
    app.state.mcp = mcp
    app.state.mcp_http_app = mcp_http_app

    @app.middleware("http")
    async def enforce_mcp_bearer(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if _is_mcp_path(request.url.path):
            store = await asyncio.to_thread(_load_store_config, app.state.conn)
            authorization = request.headers.get("authorization")
            if not verify_bearer_authorization(authorization, store.mcp_bearer_token_hash):
                return JSONResponse(status_code=401, content={"detail": "unauthorized"})
        return await call_next(request)

    app.include_router(webhook_router)
    app.include_router(connect_router)
    app.mount("/", mcp_http_app)
    return app
