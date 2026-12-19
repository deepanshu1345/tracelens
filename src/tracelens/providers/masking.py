"""Keep personal data in message contents from reaching the wrapped provider."""

from __future__ import annotations

from collections import Counter
from typing import Any

from tracelens.masking.mask import mask, unmask


class MaskingProvider:
    """Masks `messages[].content` only; other request fields are forwarded as they are."""

    def __init__(self, inner: Any):
        self._inner = inner
        self.name = inner.name

    async def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        mapping: dict[str, str] = {}
        counts: Counter[str] = Counter()
        messages = []
        for message in payload["messages"]:
            result = mask(message["content"], start=counts)
            mapping.update(result.mapping)
            counts.update(result.counts)
            messages.append({**message, "content": result.masked})

        response = await self._inner.complete({**payload, "messages": messages})

        return {
            **response,
            "choices": [_restore(choice, mapping) for choice in response["choices"]],
            "tracelens": {**response.get("tracelens", {}), "pii_masked": dict(counts)},
        }

    async def aclose(self) -> None:
        close = getattr(self._inner, "aclose", None)
        if close is not None:
            await close()


def _restore(choice: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    message = choice.get("message") or {}
    content = message.get("content")
    if not isinstance(content, str):
        return choice
    return {**choice, "message": {**message, "content": unmask(content, mapping)}}
