"""Stage 1 deterministic Instagram inquiry noise filtering."""

from __future__ import annotations

import re

_MENTION_PATTERN = re.compile(r"@[A-Za-z0-9._]+")
_ALNUM_PATTERN = re.compile(r"[A-Za-z0-9]")
_SIZING_TOKEN_PATTERN = re.compile(
    r"\b(?:"
    r"size|sizing|fit|fits|true\s+to\s+size|runs?\s+small|runs?\s+large|"
    r"xs|s|m|l|xl|xxl|xxxl|2xl|3xl|"
    r"ft|feet|inch|inches|in|cm|lb|lbs|pound|pounds|kg|kilogram|"
    r"height|weight|chest|waist|inseam|shoulder|sleeve|"
    r"stock|restock|restocking|available|inventory|in\s+stock|"
    r"hoodie|hoodies|tee|tees|t-shirt|shirt|shirts|pants|joggers|"
    r"jacket|jackets|sweatshirt|crewneck|shorts|dress|skirt|jeans|leggings|"
    r"what\s+size|which\s+size|m\s+or\s+l|s\s+or\s+m|l\s+or\s+xl|"
    r"2[4-9]|3[0-8]|4[0-4]"
    r")\b",
    re.IGNORECASE,
)


def classify_stage1_noise(text: str, is_brand_sender: bool) -> tuple[bool, str | None]:
    """Return whether an inbound IG message should be dropped before event emission."""
    if is_brand_sender:
        return True, "brand_self_message"
    stripped = text.strip()
    if not stripped or not _ALNUM_PATTERN.search(stripped):
        return True, "empty_or_emoji_only"
    if _MENTION_PATTERN.search(stripped):
        without_mentions = _MENTION_PATTERN.sub(" ", stripped)
        if not _SIZING_TOKEN_PATTERN.search(without_mentions):
            return True, "bare_mention_no_sizing_token"
    return False, None
