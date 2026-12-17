"""Unmask a stream of text chunks when a placeholder may straddle two of them.

A provider's SSE stream delivers text in arbitrary-sized pieces; nothing
guarantees `<EMAIL_1>` arrives whole in one chunk rather than split as
`<EMA` then `IL_1>`. `StreamUnmasker` holds back only the minimum needed --
a trailing `<...` with no closing `>` yet -- rather than buffering whole
sentences, so ordinary chunks pass straight through with no added latency.
"""

from __future__ import annotations

import re

from tracelens.masking.mask import unmask

# A placeholder is always a bounded, known shape -- letters then digits --
# so an incomplete tail can only be an open "<" not yet followed by ">".
# This is deliberately permissive about what's inside: by the time `unmask`
# runs on the flushed text, an invalid shape simply won't match any mapping
# entry and passes through unchanged, same as any other unknown placeholder.
_OPEN_TAIL = re.compile(r"<[A-Z]*(?:_\d*)?$")


class StreamUnmasker:
    """Feed chunks in order; each call returns the text that's now safe to
    emit. Call `flush()` once the stream ends to release anything held back.
    """

    def __init__(self, mapping: dict[str, str]) -> None:
        self._mapping = mapping
        self._held = ""

    def feed(self, chunk: str) -> str:
        text = self._held + chunk
        match = _OPEN_TAIL.search(text)
        if match and ">" not in text[match.start() :]:
            safe, self._held = text[: match.start()], text[match.start() :]
        else:
            safe, self._held = text, ""
        return unmask(safe, self._mapping)

    def flush(self) -> str:
        remainder = self._held
        self._held = ""
        return unmask(remainder, self._mapping)
