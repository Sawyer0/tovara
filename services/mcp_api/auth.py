"""Constant-time capability-token and admin-session verification helpers."""

from __future__ import annotations

import hashlib
import hmac


def hash_capability_token(raw_token: str) -> str:
    """Return the lowercase SHA-256 hex digest of a capability token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


hash_token = hash_capability_token


def _constant_time_hash_match(raw_value: str | None, expected_hash: str | None) -> bool:
    if raw_value is None or expected_hash is None:
        return False
    trimmed_value = raw_value.strip()
    expected = expected_hash.strip().lower()
    if not trimmed_value or not expected:
        return False
    digest = hash_capability_token(trimmed_value)
    return hmac.compare_digest(digest, expected)


def verify_bearer_authorization(
    authorization_header: str | None, expected_token_hash: str | None
) -> bool:
    """Verify ``Authorization: Bearer <token>`` in constant time."""
    if authorization_header is None or expected_token_hash is None:
        return False
    stripped = authorization_header.strip()
    if not stripped or "\t" in stripped:
        return False
    scheme, separator, raw_token = stripped.partition(" ")
    if separator == "" or scheme.lower() != "bearer":
        return False
    if not raw_token or any(character.isspace() for character in raw_token):
        return False
    return _constant_time_hash_match(raw_token, expected_token_hash)


def verify_admin_session_cookie(cookie_value: str | None, expected_secret_hash: str | None) -> bool:
    """Verify an admin session cookie value against its stored hash."""
    return _constant_time_hash_match(cookie_value, expected_secret_hash)


verify_admin_session = verify_admin_session_cookie
