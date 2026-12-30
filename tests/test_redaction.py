"""Redaction tests."""

from __future__ import annotations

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
