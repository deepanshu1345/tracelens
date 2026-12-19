"""Reversible PII masking: replace spans with placeholders, then restore them.

Per collab/CONTRACTS.md: `mask` returns the masked text and a mapping kept
only in memory for the one request; `unmask` restores values from that
mapping and never raises on a placeholder it doesn't recognise, because a
streamed response may be unmasking chunk-by-chunk before the mapping's
owner has seen every placeholder that will ever appear.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field

from tracelens.masking.detectors import find_pii_spans

_PLACEHOLDER = re.compile(r"<([A-Z]+)_(\d+)>")


@dataclass(frozen=True, slots=True)
class MaskResult:
    masked: str
    mapping: dict[str, str]
    counts: dict[str, int] = field(default_factory=dict)


def mask(text: str, start: Mapping[str, int] | None = None) -> MaskResult:
    """Replace every detected PII span with a `<TYPE_N>` placeholder.

    N starts at 1 per type (or after `start[type]`, so several texts masked for
    one request never share a placeholder), in the order spans appear left to
    right -- so masking is deterministic and the same input always produces
    the same placeholder for the same value's position, which matters for
    tests and for a human skimming a masked log line.
    """
    spans = find_pii_spans(text)
    if not spans:
        return MaskResult(masked=text, mapping={}, counts={})

    start = start or {}
    mapping: dict[str, str] = {}
    counts: Counter[str] = Counter()
    pieces: list[str] = []
    cursor = 0
    for span in spans:
        pieces.append(text[cursor : span.start])
        counts[span.type_name] += 1
        placeholder = f"<{span.type_name}_{start.get(span.type_name, 0) + counts[span.type_name]}>"
        mapping[placeholder] = text[span.start : span.end]
        pieces.append(placeholder)
        cursor = span.end
    pieces.append(text[cursor:])

    return MaskResult(masked="".join(pieces), mapping=mapping, counts=dict(counts))


def unmask(text: str, mapping: dict[str, str]) -> str:
    """Restore every placeholder in `text` that `mapping` has a value for.

    A placeholder not in `mapping` is left exactly as written -- never an
    error -- since during streaming it may belong to a mapping the caller
    hasn't merged in yet (see C4: a placeholder split across chunks).
    """

    def replace(match: re.Match) -> str:
        return mapping.get(match.group(0), match.group(0))

    return _PLACEHOLDER.sub(replace, text)
