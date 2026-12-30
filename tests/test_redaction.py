"""Redaction tests."""

from __future__ import annotations

from typing import cast

from tovara_core.redaction import redact_mapping, redact_text


def test_redact_text_scrubs_bearer_headers_and_emails() -> None:
    text = "request failed Authorization: Bearer tok_live_123 for founder@brand.com"
    redacted = redact_text(text)
    assert "tok_live_123" not in redacted
    assert "founder@brand.com" not in redacted
    assert redacted.count("[REDACTED]") == 2
    assert "Authorization: [REDACTED]" in redacted


def test_redact_text_scrubs_action_tokens_queries_and_secret_values() -> None:
    text = (
        "open https://shop.example/actions/act_secret-token_123 "
        "and /callback?token=cap_abc123&x=1 "
        "client_secret=shh_secret webhook_secret: wh_123"
    )
    redacted = redact_text(text)
    for leaked in ("act_secret-token_123", "cap_abc123", "shh_secret", "wh_123"):
        assert leaked not in redacted
    assert "/actions/[REDACTED]" in redacted
    assert "?token=[REDACTED]" in redacted
    assert "client_secret=[REDACTED]" in redacted


def test_redact_text_scrubs_webhooks_and_compound_key_names() -> None:
    text = (
        "wake https://sprite.example/webhooks/meta/ingress_secret_123?bootstrap_token=boot_abc "
        "ingress_token=ing_token mcp_bearer_token: mcp_value_xyz action_token=act_tok "
        "admin_session_secret=admin_sec"
    )
    redacted = redact_text(text)
    for leaked in (
        "ingress_secret_123",
        "boot_abc",
        "ing_token",
        "mcp_value_xyz",
        "act_tok",
        "admin_sec",
    ):
        assert leaked not in redacted
    assert "/webhooks/meta/[REDACTED]" in redacted
    assert "bootstrap_token=[REDACTED]" in redacted
    assert "ingress_token=[REDACTED]" in redacted
    assert "mcp_bearer_token: [REDACTED]" in redacted
    assert "action_token=[REDACTED]" in redacted
    assert "admin_session_secret=[REDACTED]" in redacted


def test_redact_text_scrubs_multi_cookie_and_webhook_signature_headers() -> None:
    text = (
        "Cookie: __Host-tovara_admin=admin_cookie_value; theme=dark; lang=en\n"
        "Set-Cookie: __Host-tovara_admin=second_cookie; Path=/; HttpOnly; Secure\n"
        "webhook-signature: v1,AbCd+/Ef==\n"
        "next_header: kept"
    )
    redacted = redact_text(text)
    assert "__Host-tovara_admin" not in redacted
    assert "admin_cookie_value" not in redacted
    assert "second_cookie" not in redacted
    assert "theme=dark" not in redacted
    assert "AbCd+/Ef==" not in redacted
    assert "Cookie: [REDACTED]" in redacted
    assert "Set-Cookie: [REDACTED]" in redacted
    assert "webhook-signature: [REDACTED]" in redacted
    assert "next_header: kept" in redacted


def test_redact_mapping_recurses_into_sets_and_frozensets() -> None:
    redacted = redact_mapping(
        {
            "notes": {
                "founder@brand.com",
                "Authorization: Bearer tok_live_123",
            },
            "flags": frozenset({"token=abc123", "ok"}),
        }
    )
    notes = redacted["notes"]
    flags = redacted["flags"]
    assert isinstance(notes, list)
    assert isinstance(flags, list)
    collected: list[object] = [*cast(list[object], notes), *cast(list[object], flags)]
    joined = "\n".join(str(item) for item in collected)
    assert "founder@brand.com" not in joined
    assert "tok_live_123" not in joined
    assert "abc123" not in joined
    assert "ok" in joined


def test_redact_mapping_recurses_and_redacts_sensitive_keys() -> None:
    payload = {
        "Authorization": "Bearer tok_live_123",
        "founder_email": "founder@brand.com",
        "headers": {"x-request-id": "req_1", "webhook_secret": "whsec_123"},
        "message": "contact founder@brand.com with token=abc123",
        "events": [{"email": "buyer@example.com", "note": "ok"}],
        "count": 3,
    }
    redacted = redact_mapping(payload)
    assert redacted["Authorization"] == "[REDACTED]"
    assert redacted["founder_email"] == "[REDACTED]"
    assert redacted["headers"] == {
        "x-request-id": "req_1",
        "webhook_secret": "[REDACTED]",
    }
    assert redacted["message"] == "contact [REDACTED] with token=[REDACTED]"
    assert redacted["events"] == [{"email": "[REDACTED]", "note": "ok"}]
    assert redacted["count"] == 3
    assert "founder@brand.com" not in str(redacted)
    assert "tok_live_123" not in str(redacted)
