"""A deterministic stand-in for a real provider: no network, no API key."""

from __future__ import annotations

import hashlib
import json
from typing import Any


class FakeProvider:
    """Token counts are whitespace-separated words, not a real tokenizer's output."""

    name = "fake"

    async def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        messages = payload["messages"]
        last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        reply = f"Fake reply to: {last_user}"
        prompt_tokens = sum(len(m["content"].split()) for m in messages)
        completion_tokens = len(reply.split())
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

        return {
            "id": f"chatcmpl-fake-{digest[:16]}",
            "object": "chat.completion",
            "created": 0,
            "model": payload["model"],
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": reply},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        }
