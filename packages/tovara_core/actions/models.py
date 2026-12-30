"""Pydantic records and typed errors for single-use action tokens and audit logs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from tovara_core.storage.models import AuditLogRecord as AuditLogRecord

__all__ = [
    "ACTION_TOKEN_ACTION_TYPES",
    "ActionTokenActionType",
    "ActionTokenAlreadyConsumedError",
    "ActionTokenError",
    "ActionTokenExpiredError",
    "ActionTokenNotFoundError",
    "ActionTokenRecord",
    "AuditLogRecord",
    "UnsupportedActionTypeError",
]

ActionTokenActionType = Literal["approve_size_table", "pause_outbound", "upgrade_turnkey"]
ACTION_TOKEN_ACTION_TYPES: tuple[ActionTokenActionType, ...] = (
    "approve_size_table",
    "pause_outbound",
    "upgrade_turnkey",
)


class ActionTokenRecord(BaseModel):
    """Persisted single-use HITL action token row."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    token_hash: str
    action_type: ActionTokenActionType
    target_id: str
    expires_at_utc: str
    consumed_at_utc: str | None = None
    created_at_utc: str


class ActionTokenError(Exception):
    """Base error for action token lookup and redemption failures."""

    code: str = "action_token_error"


class ActionTokenNotFoundError(ActionTokenError):
    """Raised when a presented action token hash does not exist."""

    code: str = "not_found"


class ActionTokenExpiredError(ActionTokenError):
    """Raised when an action token is past its expiry timestamp."""

    code: str = "expired"


class ActionTokenAlreadyConsumedError(ActionTokenError):
    """Raised when an action token has already been consumed."""

    code: str = "already_consumed"


class UnsupportedActionTypeError(ValueError):
    """Raised when a stored action token has an unsupported action type."""
