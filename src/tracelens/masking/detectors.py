"""Find PII spans in text, checksum-validating where a checksum exists.

Each detector returns `(start, end, type_name)` spans. A regex alone
over-matches: "12 digits" catches a tracking number as readily as an
Aadhaar number. Where a real checksum exists (Aadhaar, card), a regex match
that fails it is not reported at all -- see collab/CONTRACTS.md on why a
false positive here is worse than a false negative.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from tracelens.masking.checksums import is_valid_luhn, is_valid_verhoeff

_EMAIL = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
# Not preceded or followed by another digit, so the tail of a longer number
# (a 12-digit ticket id) is not read as a phone. Accepts +91 or a leading 0,
# and the common 5+5 grouping ("98765 43210").
_INDIAN_MOBILE = re.compile(r"(?<![\d+])(?:\+91[\-\s]?|0)?[6-9]\d{4}[\-\s]?\d{5}(?!\d)")
_PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
# Aadhaar and card numbers may be written with spaces or dashes grouping the
# digits; the raw-digit span under those separators is what the checksum
# actually validates.
_AADHAAR_CANDIDATE = re.compile(r"\b\d{4}[\-\s]?\d{4}[\-\s]?\d{4}\b")
# Starts and ends on a digit, so a trailing space is never part of the span.
_CARD_CANDIDATE = re.compile(r"\b\d(?:[\-\s]?\d){12,18}\b")


@dataclass(frozen=True, slots=True)
class Span:
    start: int
    end: int
    type_name: str


def _digits_only(text: str) -> str:
    return re.sub(r"[\-\s]", "", text)


def _find_card_spans(text: str) -> list[Span]:
    spans = []
    for match in _CARD_CANDIDATE.finditer(text):
        raw = match.group()
        digits = _digits_only(raw)
        if 13 <= len(digits) <= 19 and is_valid_luhn(digits):
            spans.append(Span(match.start(), match.end(), "CARD"))
    return spans


def _find_aadhaar_spans(text: str) -> list[Span]:
    spans = []
    for match in _AADHAAR_CANDIDATE.finditer(text):
        digits = _digits_only(match.group())
        if len(digits) == 12 and is_valid_verhoeff(digits):
            spans.append(Span(match.start(), match.end(), "AADHAAR"))
    return spans


def _find_simple_spans(pattern: re.Pattern, type_name: str, text: str) -> list[Span]:
    return [Span(m.start(), m.end(), type_name) for m in pattern.finditer(text)]


def find_pii_spans(text: str) -> list[Span]:
    """Every PII span in `text`, longest-match-wins where spans overlap.

    Detector precedence when spans overlap (per collab/CONTRACTS.md): card >
    aadhaar > pan > mobile > email > ipv4. A card number can contain a
    sub-sequence that looks like a mobile number; once a span is claimed by
    a higher-precedence detector, no lower-precedence detector may claim any
    part of it.
    """
    precedence = ["CARD", "AADHAAR", "PAN", "MOBILE", "EMAIL", "IPV4"]
    candidates: dict[str, list[Span]] = {
        "CARD": _find_card_spans(text),
        "AADHAAR": _find_aadhaar_spans(text),
        "PAN": _find_simple_spans(_PAN, "PAN", text),
        "MOBILE": _find_simple_spans(_INDIAN_MOBILE, "MOBILE", text),
        "EMAIL": _find_simple_spans(_EMAIL, "EMAIL", text),
        "IPV4": _find_simple_spans(_IPV4, "IPV4", text),
    }

    claimed: list[tuple[int, int]] = []
    result: list[Span] = []
    for type_name in precedence:
        for span in candidates[type_name]:
            if any(span.start < end and start < span.end for start, end in claimed):
                continue
            claimed.append((span.start, span.end))
            result.append(span)

    return sorted(result, key=lambda s: s.start)
