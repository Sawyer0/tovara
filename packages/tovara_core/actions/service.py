"""Single-use hashed action token minting, preview, and atomic redemption."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import timedelta
from typing import cast

from tovara_core.actions.models import (
    ACTION_TOKEN_ACTION_TYPES,
    ActionTokenActionType,
    ActionTokenAlreadyConsumedError,
    ActionTokenExpiredError,
    ActionTokenNotFoundError,
    ActionTokenRecord,
    UnsupportedActionTypeError,
)
from tovara_core.clock import Clock, format_utc
from tovara_core.storage.connection import immediate_transaction


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _row_to_record(row: sqlite3.Row) -> ActionTokenRecord:
    raw_action_type = cast(str, row["action_type"])
    if raw_action_type not in ACTION_TOKEN_ACTION_TYPES:
        raise UnsupportedActionTypeError(f"unsupported action_type: {raw_action_type}")
    return ActionTokenRecord(
        token_hash=cast(str, row["token_hash"]),
        action_type=raw_action_type,
        target_id=cast(str, row["target_id"]),
        expires_at_utc=cast(str, row["expires_at_utc"]),
        consumed_at_utc=cast(str | None, row["consumed_at_utc"]),
        created_at_utc=cast(str, row["created_at_utc"]),
    )


class ActionTokenService:
    """Mint, preview, and atomically redeem single-use action tokens."""

    def __init__(self, conn: sqlite3.Connection, clock: Clock) -> None:
        self._conn = conn
        self._clock = clock

    def mint_token(
        self,
        action_type: ActionTokenActionType,
        target_id: str,
        ttl_seconds: int,
    ) -> str:
        """Store only the SHA-256 hash of a new action token and return the raw token."""
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        raw_token = f"act_{secrets.token_urlsafe(32)}"
        token_hash = _hash_token(raw_token)
        now_utc = self._clock.now_utc()
        now_iso = format_utc(now_utc)
        expires_at_utc = format_utc(now_utc + timedelta(seconds=ttl_seconds))
        with immediate_transaction(self._conn):
            self._conn.execute(
                """
                INSERT INTO action_tokens (
                    token_hash, action_type, target_id, expires_at_utc,
                    consumed_at_utc, created_at_utc
                ) VALUES (?, ?, ?, ?, NULL, ?)
                """,
                (token_hash, action_type, target_id, expires_at_utc, now_iso),
            )
        return raw_token

    def preview_token(self, raw_token: str) -> ActionTokenRecord | None:
        """Return an unconsumed, unexpired token record without writing to SQLite."""
        row = self._conn.execute(
            """
            SELECT token_hash, action_type, target_id, expires_at_utc,
                   consumed_at_utc, created_at_utc
            FROM action_tokens
            WHERE token_hash = ?
            """,
            (_hash_token(raw_token),),
        ).fetchone()
        if row is None:
            return None
        record = _row_to_record(row)
        if record.consumed_at_utc is not None:
            return None
        if record.expires_at_utc <= self._clock.now_iso():
            return None
        return record

    def redeem_token(self, raw_token: str, actor: str) -> ActionTokenRecord:
        """Atomically consume a token and record exactly one audit_log row."""
        token_hash = _hash_token(raw_token)
        with immediate_transaction(self._conn):
            now_iso = self._clock.now_iso()
            row = self._conn.execute(
                """
                SELECT token_hash, action_type, target_id, expires_at_utc,
                       consumed_at_utc, created_at_utc
                FROM action_tokens
                WHERE token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
            if row is None:
                raise ActionTokenNotFoundError("action token not found")
            existing = _row_to_record(row)
            if existing.consumed_at_utc is not None:
                raise ActionTokenAlreadyConsumedError("action token already consumed")
            if existing.expires_at_utc <= now_iso:
                raise ActionTokenExpiredError("action token expired")
            updated_row = self._conn.execute(
                """
                UPDATE action_tokens
                SET consumed_at_utc = ?
                WHERE token_hash = ? AND consumed_at_utc IS NULL
                RETURNING *
                """,
                (now_iso, token_hash),
            ).fetchone()
            if updated_row is None:
                raise ActionTokenAlreadyConsumedError("action token already consumed")
            updated = _row_to_record(updated_row)
            metadata_json = json.dumps({"action_type": updated.action_type}, sort_keys=True)
            self._conn.execute(
                """
                INSERT INTO audit_log (
                    audit_id, actor, action, target_id, outcome, metadata_json, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"aud_{uuid.uuid4().hex}",
                    actor,
                    updated.action_type,
                    updated.target_id,
                    "consumed",
                    metadata_json,
                    now_iso,
                ),
            )
            return updated
