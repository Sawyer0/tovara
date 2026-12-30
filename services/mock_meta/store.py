"""In-memory Meta Graph v22.0 sandbox store."""

from __future__ import annotations

import copy
import threading
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from tovara_core.clock import Clock, UtcClock


class MockMetaError(Exception):
    """Structured Meta Graph API error returned by the sandbox."""

    def __init__(
        self,
        status_code: int,
        message: str,
        *,
        error_type: str = "GraphMethodException",
        code: int = 100,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.error_type = error_type
        self.code = code

    def to_payload(self) -> dict[str, Any]:
        return {
            "error": {
                "message": self.message,
                "type": self.error_type,
                "code": self.code,
            }
        }


class MockMetaStore:
    """Thread-safe in-memory store for comments, messages, and replies."""

    def __init__(self, *, clock: Clock | None = None) -> None:
        self._clock: Clock = clock if clock is not None else UtcClock()
        self._lock = threading.Lock()
        self._comments: dict[str, dict[str, Any]] = {}
        self._messages: dict[str, dict[str, Any]] = {}
        self._replies: list[dict[str, Any]] = []
        self._replied_comment_ids: set[str] = set()

    def now_iso(self) -> str:
        """Return the current sandbox timestamp from the injected clock."""
        return self._clock.now_iso()

    def now_epoch(self) -> int:
        """Return current Unix seconds from the injected clock."""
        return int(self._clock.now_utc().timestamp())

    def seed_comment(
        self,
        *,
        comment_id: str,
        text: str,
        media_id: str,
        from_id: str,
        from_username: str = "sizing_customer",
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        comment: dict[str, Any] = {
            "id": comment_id,
            "text": text,
            "from": {"id": from_id, "username": from_username},
            "media": {"id": media_id},
            "timestamp": timestamp if timestamp is not None else self.now_iso(),
        }
        with self._lock:
            self._comments[comment_id] = copy.deepcopy(comment)
        return comment

    def seed_message(
        self,
        *,
        message_id: str,
        text: str,
        from_id: str,
        created_time: str | None = None,
    ) -> dict[str, Any]:
        message: dict[str, Any] = {
            "id": message_id,
            "message": text,
            "from": {"id": from_id},
            "created_time": created_time if created_time is not None else self.now_iso(),
        }
        with self._lock:
            self._messages[message_id] = copy.deepcopy(message)
        return message

    def get_object(self, object_id: str, *, fields: Sequence[str] | None = None) -> dict[str, Any]:
        with self._lock:
            found = self._comments.get(object_id)
            if found is None:
                found = self._messages.get(object_id)
            if found is None:
                raise MockMetaError(
                    404,
                    f"Unsupported get request for object {object_id}",
                    error_type="GraphMethodException",
                    code=100,
                )
            if fields is None:
                return copy.deepcopy(found)
            projected: dict[str, Any] = {"id": found["id"]}
            for field in fields:
                if field != "id" and field in found:
                    projected[field] = copy.deepcopy(found[field])
            return projected

    def send_message(
        self,
        *,
        ig_user_id: str,
        recipient: Mapping[str, Any],
        text: str,
    ) -> dict[str, Any]:
        if not text.strip():
            raise MockMetaError(
                400,
                "Message text is required",
                error_type="GraphMethodException",
                code=100,
            )
        comment_id = self._optional_identifier(recipient.get("comment_id"), "comment_id")
        recipient_id = self._optional_identifier(recipient.get("id"), "id")
        if (comment_id is None) == (recipient_id is None):
            raise MockMetaError(
                400,
                "Recipient must contain exactly one of comment_id or id",
                error_type="GraphMethodException",
                code=100,
            )
        message_id = f"mid_{uuid.uuid4().hex}"
        created_at = self.now_iso()
        with self._lock:
            if comment_id is not None:
                comment = self._comments.get(comment_id)
                if comment is None:
                    raise MockMetaError(
                        400,
                        "Comment not found",
                        error_type="GraphMethodException",
                        code=100,
                    )
                if comment_id in self._replied_comment_ids:
                    raise MockMetaError(
                        400,
                        "This comment already received an Instagram private reply",
                        error_type="OAuthException",
                        code=100,
                    )
                self._replied_comment_ids.add(comment_id)
                resolved_recipient_id = str(comment["from"]["id"])
                record: dict[str, Any] = {
                    "ig_user_id": ig_user_id,
                    "comment_id": comment_id,
                    "recipient_id": resolved_recipient_id,
                    "recipient_kind": "comment",
                    "text": text,
                    "message_id": message_id,
                    "created_at": created_at,
                }
            else:
                assert recipient_id is not None
                resolved_recipient_id = recipient_id
                record = {
                    "ig_user_id": ig_user_id,
                    "recipient_id": resolved_recipient_id,
                    "recipient_kind": "dm",
                    "text": text,
                    "message_id": message_id,
                    "created_at": created_at,
                }
            self._replies.append(record)
        return {"recipient_id": resolved_recipient_id, "message_id": message_id}

    def list_replies(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._replies)

    def list_objects(self) -> dict[str, Any]:
        with self._lock:
            return {
                "comments": copy.deepcopy(self._comments),
                "messages": copy.deepcopy(self._messages),
                "replies": copy.deepcopy(self._replies),
            }

    def reset(self) -> None:
        with self._lock:
            self._comments.clear()
            self._messages.clear()
            self._replies.clear()
            self._replied_comment_ids.clear()

    @staticmethod
    def _optional_identifier(value: Any, label: str) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise MockMetaError(
                400,
                f"Recipient {label} must be a non-empty string",
                error_type="GraphMethodException",
                code=100,
            )
        return value
