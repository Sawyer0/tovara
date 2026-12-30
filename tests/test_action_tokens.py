"""Action token minting, preview, and atomic redemption tests."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.clock import ManualClock
from tovara_core.actions import (
    ActionTokenAlreadyConsumedError,
    ActionTokenExpiredError,
    ActionTokenNotFoundError,
    ActionTokenRecord,
    ActionTokenService,
)
from tovara_core.storage.connection import open_sqlite
from tovara_core.storage.schema import initialize_schema

ActionEnv = tuple[ActionTokenService, sqlite3.Connection, ManualClock]


@pytest.fixture
def action_env(tmp_path: Path) -> Iterator[ActionEnv]:
    conn = open_sqlite(tmp_path / "tovara.sqlite")
    clock = ManualClock()
    initialize_schema(conn, clock)
    try:
        yield ActionTokenService(conn, clock), conn, clock
    finally:
        conn.close()


def test_mint_stores_only_sha256_hash_and_no_audit(action_env: ActionEnv) -> None:
    service, conn, _clock = action_env

    raw_token = service.mint_token("approve_size_table", "st_123", ttl_seconds=300)

    assert raw_token.startswith("act_")
    expected_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    rows = conn.execute("SELECT token_hash, consumed_at_utc FROM action_tokens").fetchall()
    assert len(rows) == 1
    assert rows[0]["token_hash"] == expected_hash
    assert len(expected_hash) == 64
    assert rows[0]["token_hash"] != raw_token
    assert rows[0]["consumed_at_utc"] is None
    audit_count = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    assert audit_count == 0


def test_preview_returns_record_without_consuming(action_env: ActionEnv) -> None:
    service, conn, _clock = action_env
    raw_token = service.mint_token("pause_outbound", "store", ttl_seconds=600)

    first = service.preview_token(raw_token)
    assert isinstance(first, ActionTokenRecord)
    assert first.action_type == "pause_outbound"
    assert first.target_id == "store"
    assert first.consumed_at_utc is None

    second = service.preview_token(raw_token)
    assert second is not None
    assert second.token_hash == first.token_hash

    row = conn.execute(
        "SELECT consumed_at_utc FROM action_tokens WHERE token_hash = ?",
        (first.token_hash,),
    ).fetchone()
    assert row["consumed_at_utc"] is None
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0


def test_redeem_consumes_token_and_writes_single_audit(action_env: ActionEnv) -> None:
    service, conn, clock = action_env
    raw_token = service.mint_token("approve_size_table", "st_123", ttl_seconds=300)
    expected_hash = hashlib.sha256(raw_token.encode()).hexdigest()

    record = service.redeem_token(raw_token, "founder@shop.test")

    assert record.consumed_at_utc == clock.now_iso()
    assert record.token_hash == expected_hash

    audit_rows = conn.execute("SELECT * FROM audit_log").fetchall()
    assert len(audit_rows) == 1
    audit = audit_rows[0]
    assert audit["audit_id"].startswith("aud_")
    assert audit["actor"] == "founder@shop.test"
    assert audit["action"] == "approve_size_table"
    assert audit["target_id"] == "st_123"
    assert audit["outcome"] == "consumed"
    assert audit["created_at_utc"] == clock.now_iso()
    assert raw_token not in audit["metadata_json"]
    assert json.loads(audit["metadata_json"]) == {"action_type": "approve_size_table"}


def test_second_redeem_fails_closed_without_duplicate_audit(action_env: ActionEnv) -> None:
    service, conn, clock = action_env
    raw_token = service.mint_token("upgrade_turnkey", "store", ttl_seconds=300)
    first = service.redeem_token(raw_token, "founder@shop.test")
    clock.advance(30)

    with pytest.raises(ActionTokenAlreadyConsumedError) as error:
        service.redeem_token(raw_token, "attacker@shop.test")

    assert error.value.code == "already_consumed"
    row = conn.execute("SELECT consumed_at_utc FROM action_tokens").fetchone()
    assert row["consumed_at_utc"] == first.consumed_at_utc
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 1


def test_preview_after_redeem_returns_none(action_env: ActionEnv) -> None:
    service, _conn, _clock = action_env
    raw_token = service.mint_token("approve_size_table", "st_123", ttl_seconds=300)
    service.redeem_token(raw_token, "founder@shop.test")

    assert service.preview_token(raw_token) is None


def test_expired_token_preview_none_and_redeem_raises(action_env: ActionEnv) -> None:
    service, conn, clock = action_env
    raw_token = service.mint_token("approve_size_table", "st_123", ttl_seconds=60)
    clock.advance(60)

    assert service.preview_token(raw_token) is None
    with pytest.raises(ActionTokenExpiredError) as error:
        service.redeem_token(raw_token, "founder@shop.test")

    assert error.value.code == "expired"
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0
    row = conn.execute("SELECT consumed_at_utc FROM action_tokens").fetchone()
    assert row["consumed_at_utc"] is None


def test_unknown_token_preview_none_and_redeem_not_found(action_env: ActionEnv) -> None:
    service, conn, _clock = action_env

    assert service.preview_token("act_unknown") is None
    with pytest.raises(ActionTokenNotFoundError) as error:
        service.redeem_token("act_unknown", "founder@shop.test")

    assert error.value.code == "not_found"
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0


def test_redeem_rolls_back_consumption_when_audit_insert_fails(action_env: ActionEnv) -> None:
    service, conn, clock = action_env
    raw_token = service.mint_token("approve_size_table", "st_123", ttl_seconds=300)
    conn.execute(
        "CREATE TRIGGER fail_audit BEFORE INSERT ON audit_log "
        "BEGIN SELECT RAISE(ABORT, 'audit insert failed'); END;"
    )

    with pytest.raises(sqlite3.Error):
        service.redeem_token(raw_token, "founder@shop.test")

    row = conn.execute("SELECT consumed_at_utc FROM action_tokens").fetchone()
    assert row["consumed_at_utc"] is None
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0

    conn.execute("DROP TRIGGER fail_audit")
    redeemed = service.redeem_token(raw_token, "founder@shop.test")
    assert redeemed.consumed_at_utc == clock.now_iso()
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 1


@pytest.mark.parametrize("ttl_seconds", [0, -1])
def test_non_positive_ttl_raises_value_error(
    action_env: ActionEnv,
    ttl_seconds: int,
) -> None:
    service, conn, _clock = action_env

    with pytest.raises(ValueError):
        service.mint_token("pause_outbound", "store", ttl_seconds=ttl_seconds)

    assert conn.execute("SELECT COUNT(*) FROM action_tokens").fetchone()[0] == 0
