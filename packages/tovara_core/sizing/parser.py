"""Deterministic garment size-table parsing into canonical centimeter measurements."""

from __future__ import annotations

import html
import json
import math
import re
from typing import Any, cast

_CM_PER_INCH = 2.54
_SIZE_RANK = {"XS": 0, "S": 1, "M": 2, "L": 3, "XL": 4, "XXL": 5, "XXXL": 6}
_UNIT_WORDS = {"cm", "in", "inch", "inches", "centimeter", "centimeters"}
_NUMBER = r"-?\d+(?:\.\d+)?"
_UNIT = r'(?:cm|centimeters?|in(?:ch(?:es)?)?|"|″)'
_SIZE_TOKEN = r"(?:xs|s|m|l|xl|xxl|xxxl|2xl|3xl|small|medium|large|\d+(?:\.\d+)?)"
_PAIRS = re.compile(
    rf"\b(chest|bust|length|shoulder|sleeve|waist|hip|inseam|rise)\b"
    rf"(?:\s*[\(\[]?\s*({_UNIT})\s*[\)\]]?)?\s*[:=]?\s*({_NUMBER})(?:\s*({_UNIT}))?",
    re.IGNORECASE,
)
_UNIT_RE = re.compile(rf"({_UNIT})", re.IGNORECASE)
_NUMERIC = re.compile(r"^\d+(?:\.\d+)?$")
_SIZE_LINE = re.compile(
    rf"^\s*(?:size\s*[:=]?\s*)?({_SIZE_TOKEN})(?:\s*[:|=\-–—,]\s*|\s+)(.+)$", re.IGNORECASE
)
_SIZE_ONLY = re.compile(rf"^\s*(?:size\s*[:=]?\s*)?({_SIZE_TOKEN})\s*$", re.IGNORECASE)


class SizeTableParseError(ValueError):
    """Raised when no garment measurements can be parsed from any source."""


def _alias_map(spec: str) -> dict[str, str]:
    return {key: value for key, _, value in (item.partition("=") for item in spec.split(","))}


_SIZE_ALIASES = _alias_map(
    "xs=XS,s=S,small=S,m=M,medium=M,l=L,large=L,xl=XL,xxl=XXL,2xl=XXL,xxxl=XXXL,3xl=XXXL"
)
_MEASUREMENT_ALIASES = _alias_map(
    "chest=chest_cm,bust=chest_cm,length=length_cm,shoulder=shoulder_cm,"
    "sleeve=sleeve_cm,waist=waist_cm,hip=hip_cm,inseam=inseam_cm,rise=rise_cm"
)


def _normalize_size(raw: str) -> str | None:
    cleaned = " ".join(raw.strip().lower().split())
    if cleaned in _SIZE_ALIASES:
        return _SIZE_ALIASES[cleaned]
    return cleaned.removesuffix(".0") if _NUMERIC.match(cleaned) else None


def _unit(raw: str | None, default: str = "cm") -> str:
    if raw is None:
        return default
    token = raw.strip().lower()
    return "in" if token in {'"', "″"} or token.startswith("in") else "cm"


def _normalize_measurement(raw: str) -> str | None:
    cleaned = re.sub(r"[\(\[].*?[\)\]]", " ", raw.lower()).replace("_", " ")
    words = [token for token in cleaned.split() if token not in _UNIT_WORDS]
    return _MEASUREMENT_ALIASES.get(" ".join(words).strip(" :-"))


def _parse_pairs(text: str, default_unit: str = "cm") -> dict[str, float]:
    parsed: dict[str, float] = {}
    for match in _PAIRS.finditer(text):
        key = _normalize_measurement(match.group(1))
        unit = _unit(match.group(4) or match.group(2), default_unit)
        number = float(match.group(3))
        if key is not None and math.isfinite(number) and number > 0:
            parsed[key] = round(number * (_CM_PER_INCH if unit == "in" else 1.0), 2)
    return parsed


def _merge(target: dict[str, dict[str, float]], extra: dict[str, dict[str, float]]) -> None:
    for size, row in extra.items():
        if row:
            target.setdefault(size, {}).update(row)


def _parse_text(text: str) -> dict[str, dict[str, float]]:
    result: dict[str, dict[str, float]] = {}
    current: str | None = None
    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        match = _SIZE_LINE.match(line)
        if match is not None and (size := _normalize_size(match.group(1))) is not None:
            current = size
            _merge(result, {size: _parse_pairs(match.group(2))})
            continue
        only = _SIZE_ONLY.match(line)
        if only is not None and (size := _normalize_size(only.group(1))) is not None:
            current = size
            continue
        if current is not None:
            _merge(result, {current: _parse_pairs(line)})
    return result


def _header_specs(cells: list[str]) -> tuple[list[tuple[str | None, str]], int] | None:
    specs: list[tuple[str | None, str]] = []
    size_col: int | None = None
    for index, cell in enumerate(cells):
        if cell.lower() in {"size", "sizes", "size label", "label"}:
            size_col = index
            specs.append((None, "cm"))
            continue
        key = _normalize_measurement(cell)
        label = key.removesuffix("_cm") if key is not None else None
        unit_match = _UNIT_RE.search(cell)
        specs.append((label, _unit(unit_match.group(1) if unit_match else None)))
    if size_col is None or all(label is None for label, _ in specs):
        return None
    return specs, size_col


def _parse_table(table_html: str) -> dict[str, dict[str, float]]:
    lines: list[str] = []
    specs: list[tuple[str | None, str]] | None = None
    size_col = 0
    for row_html in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table_html, re.I | re.S):
        cells = [
            " ".join(html.unescape(re.sub(r"<[^>]+>", " ", cell)).split())
            for cell in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", row_html, re.I | re.S)
        ]
        if not cells:
            continue
        if not any(ch.isdigit() for c in cells for ch in c) and (header := _header_specs(cells)):
            specs, size_col = header
            continue
        if specs is None:
            lines.append(" ".join(cells))
        elif size_col < len(cells):
            parts = [cells[size_col]] + [
                f"{label} {cells[index]}" + ("" if _UNIT_RE.search(cells[index]) else f" {unit}")
                for index, (label, unit) in enumerate(specs)
                if index != size_col and index < len(cells) and label is not None and cells[index]
            ]
            lines.append(" ".join(parts))
    return _parse_text("\n".join(lines))


def _parse_html(body_html: str) -> dict[str, dict[str, float]]:
    result: dict[str, dict[str, float]] = {}
    for table in re.findall(r"<table\b[^>]*>(.*?)</table>", body_html, re.I | re.S):
        _merge(result, _parse_table(table))
    without = re.sub(r"<table\b[^>]*>.*?</table>", "\n", body_html, flags=re.I | re.S)
    broken = re.sub(r"</?(?:p|div|li|ul|ol|br|h[1-6])\b[^>]*>", "\n", without, flags=re.I)
    _merge(result, _parse_text(html.unescape(re.sub(r"<[^>]+>", " ", broken))))
    return result


def _values(value: Any) -> dict[str, float]:
    if isinstance(value, str):
        return _parse_pairs(value)
    if not isinstance(value, (list, dict)):
        return {}
    parsed: dict[str, float] = {}
    if isinstance(value, list):
        for item in cast(list[Any], value):
            parsed.update(_values(item))
        return parsed
    for raw_key, raw_value in cast(dict[Any, Any], value).items():
        key = _normalize_measurement(raw_key) if isinstance(raw_key, str) else None
        if key is None:
            parsed.update(_values(raw_value))
            continue
        if isinstance(raw_value, (str, int, float)) and not isinstance(raw_value, bool):
            word = key.removesuffix("_cm")
            cm = _parse_pairs(f"{word} {raw_value}").get(key)
            if cm is not None:
                parsed[key] = cm
                continue
        if isinstance(raw_value, str):
            parsed.update(_parse_pairs(raw_value))
        else:
            parsed.update(_values(raw_value))
    return parsed


def _walk_string(stripped: str, result: dict[str, dict[str, float]]) -> None:
    if not stripped:
        return
    if stripped[0] in "{[":
        try:
            decoded: Any = json.loads(stripped)
        except json.JSONDecodeError:
            decoded = None
        if isinstance(decoded, (dict, list)):
            _walk_meta(decoded, result)
            return
    _merge(result, _parse_html(stripped) if "<" in stripped else _parse_text(stripped))


def _walk_meta(value: Any, result: dict[str, dict[str, float]]) -> None:
    if isinstance(value, str):
        _walk_string(value.strip(), result)
    elif isinstance(value, list):
        for item in cast(list[Any], value):
            _walk_meta(item, result)
    elif isinstance(value, dict):
        mapping = cast(dict[Any, Any], value)
        for key in ("size", "size_label", "label"):
            maybe = mapping.get(key)
            size = _normalize_size(maybe) if isinstance(maybe, str) else None
            if size is not None and (row := _values(mapping)):
                _merge(result, {size: row})
                return
        for raw_key, raw_value in mapping.items():
            key_size = _normalize_size(raw_key) if isinstance(raw_key, str) else None
            if key_size is not None:
                _merge(result, {key_size: _values(raw_value)})
            else:
                _walk_meta(raw_value, result)


def _canonicalize(raw: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    def sort_key(size: str) -> tuple[int, float]:
        return (0, float(_SIZE_RANK[size])) if size in _SIZE_RANK else (1, float(size))

    ordered: dict[str, dict[str, float]] = {}
    for size in sorted(raw, key=sort_key):
        if raw[size]:
            ordered[size] = {key: raw[size][key] for key in sorted(raw[size])}
    return ordered


def parse_size_table(
    body_html: str,
    metafields: dict[str, Any],
    raw_techpack_text: str | None = None,
) -> dict[str, dict[str, float]]:
    """Parse garment dimensions into canonical centimeter floats keyed by size."""
    techpack = _canonicalize(_parse_text(raw_techpack_text)) if raw_techpack_text else {}
    if techpack:
        return techpack
    meta: dict[str, dict[str, float]] = {}
    _walk_meta(metafields, meta)
    meta_parsed = _canonicalize(meta)
    if meta_parsed:
        return meta_parsed
    html_parsed = _canonicalize(_parse_html(body_html))
    if html_parsed:
        return html_parsed
    raise SizeTableParseError("no parseable garment measurements found")
