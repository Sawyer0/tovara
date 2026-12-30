"""Standalone FastAPI Meta Graph v22.0 sandbox service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from services.mock_meta.store import MockMetaError, MockMetaStore

GRAPH_PREFIX = "/v22.0"
WEBHOOK_TIMEOUT_SECONDS = 5.0


class MessageRequestBody(BaseModel):
    recipient: dict[str, Any]
    message: dict[str, Any]


class CommentBody(BaseModel):
    comment_id: str
    text: str
    media_id: str = "media_drop_1"
    from_id: str = "igsid_customer_1"
    from_username: str = "sizing_customer"
    timestamp: str | None = None
    webhook_url: str | None = None
    ig_user_id: str = "ig_user_1"


class MessageBody(BaseModel):
    message_id: str
    text: str
    from_id: str = "igsid_customer_1"
    created_time: str | None = None
    webhook_url: str | None = None
    ig_user_id: str = "ig_user_1"


@dataclass(frozen=True)
class MockMetaRuntime:
    store: MockMetaStore
    webhook_url: str | None
    http_transport: httpx.AsyncBaseTransport | None


def _runtime_for_request(request: Request) -> MockMetaRuntime:
    candidate: Any = getattr(request.app.state, "runtime", None)
    if isinstance(candidate, MockMetaRuntime):
        return candidate
    raise RuntimeError("Mock Meta runtime is not initialized")


RuntimeDep = Annotated[MockMetaRuntime, Depends(_runtime_for_request)]


def _error_response(error: MockMetaError) -> JSONResponse:
    return JSONResponse(status_code=error.status_code, content=error.to_payload())


def _resolve_target_url(body_url: str | None, runtime: MockMetaRuntime) -> str:
    target = body_url if body_url is not None else runtime.webhook_url
    if target is None:
        raise HTTPException(status_code=400, detail="webhook_url is not configured")
    return target


async def _deliver_webhook(
    url: str, payload: dict[str, Any], http_transport: httpx.AsyncBaseTransport | None
) -> int:
    try:
        async with httpx.AsyncClient(
            timeout=WEBHOOK_TIMEOUT_SECONDS,
            transport=http_transport,
            follow_redirects=False,
        ) as client:
            response = await client.post(url, json=payload)
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail="Webhook delivery failed") from error
    return response.status_code


def _comment_payload(ig_user_id: str, comment: dict[str, Any], epoch_time: int) -> dict[str, Any]:
    value = {
        "id": comment["id"],
        "text": comment["text"],
        "media": comment["media"],
        "from": comment["from"],
        "timestamp": comment["timestamp"],
    }
    return {
        "object": "instagram",
        "entry": [
            {
                "id": ig_user_id,
                "time": epoch_time,
                "changes": [{"field": "comments", "value": value}],
            }
        ],
    }


def _message_payload(ig_user_id: str, message: dict[str, Any], epoch_time: int) -> dict[str, Any]:
    value = {
        "sender": message["from"],
        "recipient": {"id": ig_user_id},
        "message": {"mid": message["id"], "text": message["message"]},
        "timestamp": message["created_time"],
    }
    return {
        "object": "instagram",
        "entry": [
            {
                "id": ig_user_id,
                "time": epoch_time,
                "changes": [{"field": "messages", "value": value}],
            }
        ],
    }


router = APIRouter()


@router.get(f"{GRAPH_PREFIX}/{{object_id}}", response_model=None)
async def get_graph_object(
    object_id: str, runtime: RuntimeDep, fields: str | None = None
) -> dict[str, Any] | JSONResponse:
    field_list: list[str] | None = None
    if fields is not None:
        field_list = [part.strip() for part in fields.split(",") if part.strip()]
    try:
        return runtime.store.get_object(object_id, fields=field_list)
    except MockMetaError as error:
        return _error_response(error)


@router.post(f"{GRAPH_PREFIX}/{{ig_user_id}}/messages", response_model=None)
async def send_graph_message(
    ig_user_id: str, body: MessageRequestBody, runtime: RuntimeDep
) -> dict[str, Any] | JSONResponse:
    text = body.message.get("text")
    if not isinstance(text, str):
        return _error_response(MockMetaError(400, "Message text is required", code=100))
    try:
        return runtime.store.send_message(
            ig_user_id=ig_user_id, recipient=body.recipient, text=text
        )
    except MockMetaError as error:
        return _error_response(error)


@router.post("/mock/seed/comment")
async def seed_comment(body: CommentBody, runtime: RuntimeDep) -> dict[str, Any]:
    return runtime.store.seed_comment(
        comment_id=body.comment_id,
        text=body.text,
        media_id=body.media_id,
        from_id=body.from_id,
        from_username=body.from_username,
        timestamp=body.timestamp,
    )


@router.post("/mock/seed/message")
async def seed_message(body: MessageBody, runtime: RuntimeDep) -> dict[str, Any]:
    return runtime.store.seed_message(
        message_id=body.message_id,
        text=body.text,
        from_id=body.from_id,
        created_time=body.created_time,
    )


@router.post("/mock/trigger/comment")
async def trigger_comment(body: CommentBody, runtime: RuntimeDep) -> dict[str, Any]:
    target_url = _resolve_target_url(body.webhook_url, runtime)
    comment = runtime.store.seed_comment(
        comment_id=body.comment_id,
        text=body.text,
        media_id=body.media_id,
        from_id=body.from_id,
        from_username=body.from_username,
        timestamp=body.timestamp,
    )
    payload = _comment_payload(body.ig_user_id, comment, runtime.store.now_epoch())
    status_code = await _deliver_webhook(target_url, payload, runtime.http_transport)
    return {"comment": comment, "webhook_status_code": status_code}


@router.post("/mock/trigger/message")
async def trigger_message(body: MessageBody, runtime: RuntimeDep) -> dict[str, Any]:
    target_url = _resolve_target_url(body.webhook_url, runtime)
    message = runtime.store.seed_message(
        message_id=body.message_id,
        text=body.text,
        from_id=body.from_id,
        created_time=body.created_time,
    )
    payload = _message_payload(body.ig_user_id, message, runtime.store.now_epoch())
    status_code = await _deliver_webhook(target_url, payload, runtime.http_transport)
    return {"message": message, "webhook_status_code": status_code}


@router.get("/mock/state")
async def get_mock_state(runtime: RuntimeDep) -> dict[str, Any]:
    return runtime.store.list_objects()


@router.get("/mock/replies")
async def get_mock_replies(runtime: RuntimeDep) -> dict[str, Any]:
    return {"replies": runtime.store.list_replies()}


@router.post("/mock/reset")
async def reset_mock_state(runtime: RuntimeDep) -> dict[str, bool]:
    runtime.store.reset()
    return {"reset": True}


def create_mock_meta_app(
    *,
    store: MockMetaStore | None = None,
    webhook_url: str | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    resolved_store = store if store is not None else MockMetaStore()
    runtime = MockMetaRuntime(
        store=resolved_store, webhook_url=webhook_url, http_transport=http_transport
    )
    app = FastAPI(title="Tovara Mock Meta Graph v22.0")
    app.state.store = resolved_store
    app.state.runtime = runtime
    app.include_router(router)
    return app
