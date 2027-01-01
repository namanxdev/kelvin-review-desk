"""Decode and redact at the input boundary. Nothing downstream sees the raw inbox."""

import json
import re
from pathlib import Path


# Accept contiguous digits and common grouping, including non-breaking spaces.
# Mask ambiguous long runs too. Do not validate checksums or carrier prefixes.
_NEXT_DIGIT = r"[\s.()‐‑–—\u200b/,_-]*\d"
# A spaced slash between two complete numbers separates distinct fields.
NUMBER = re.compile(rf"\+?\d(?:{_NEXT_DIGIT}){{9,}}?(?=\s+/\s+|(?!{_NEXT_DIGIT}))")


def _replacement(match: re.Match[str]) -> str:
    value = match.group()
    digits = re.sub(r"\D", "", value)
    if len(digits) == 12 and not value.startswith("+"):
        return "[AADHAAR]"
    return "[PHONE]"


def mask(text: str) -> str:
    return NUMBER.sub(_replacement, text)


def _redact(value):
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, dict):
        return {mask(key): _redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if type(value) is int and abs(value) >= 10**9:
        return mask(str(value))
    return value


def read_inbox(path: Path) -> dict:
    # Decode JSON escapes first so escaped digits cannot bypass masking.
    return _redact(json.loads(path.read_text(encoding="utf-8-sig")))
