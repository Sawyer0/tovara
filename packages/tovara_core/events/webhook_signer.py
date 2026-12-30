"""Standard Webhooks HMAC-SHA256 v1 signing and verification."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re

_SIGNATURE_PATTERN = re.compile(r"(?:^|[\s,])v1,([^,\s]+)")


def _derive_key(secret: str) -> bytes:
    if secret.startswith("whsec_"):
        encoded = secret.removeprefix("whsec_").strip()
        if not encoded:
            raise ValueError("webhook secret is empty")
        normalized = encoded.replace("-", "+").replace("_", "/")
        padded = normalized + "=" * (-len(normalized) % 4)
        try:
            return base64.b64decode(padded, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError("webhook secret is not valid base64") from error
    return secret.encode("utf-8")


def _signed_payload(*, message_id: str, timestamp: int, payload: bytes | str) -> bytes:
    text = payload.decode("utf-8") if isinstance(payload, bytes) else payload
    return f"{message_id}.{timestamp}.{text}".encode()


def sign_standard_webhook(
    *,
    secret: str,
    message_id: str,
    timestamp: int,
    payload: bytes | str,
) -> dict[str, str]:
    """Return Standard Webhooks signature headers for one payload."""
    key = _derive_key(secret)
    signed = _signed_payload(message_id=message_id, timestamp=timestamp, payload=payload)
    digest = hmac.new(key, signed, hashlib.sha256).digest()
    signature = f"v1,{base64.b64encode(digest).decode('ascii')}"
    return {
        "webhook-id": message_id,
        "webhook-timestamp": str(timestamp),
        "webhook-signature": signature,
    }


def verify_standard_webhook(
    *,
    secret: str,
    message_id: str,
    timestamp: int,
    payload: bytes | str,
    signature_header: str,
) -> bool:
    """Verify one or more comma/space separated Standard Webhooks v1 signatures."""
    try:
        key = _derive_key(secret)
    except ValueError:
        return False
    signed = _signed_payload(message_id=message_id, timestamp=timestamp, payload=payload)
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode("ascii")
    for candidate in _SIGNATURE_PATTERN.findall(signature_header):
        if hmac.compare_digest(expected, candidate):
            return True
    return False
