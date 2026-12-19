"""Translate between the OpenAI chat-completions shape and Anthropic's
Messages API shape, in both directions.

v1 handles string message content only (no multimodal/tool-call content
blocks) -- see docs/architecture.md for that limitation. Everything here is
pure data transformation; it never calls a network.
"""

from __future__ import annotations

from typing import Any

# Anthropic requires max_tokens; OpenAI callers often omit it, relying on the
# provider's own default. There is no universally "right" default, so this
# is a documented, named constant rather than a silent magic number.
DEFAULT_MAX_TOKENS = 1024

_STOP_REASON_TO_FINISH_REASON = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "refusal": "content_filter",
}


def to_anthropic(openai_request: dict[str, Any]) -> dict[str, Any]:
    """OpenAI chat-completions request -> Anthropic Messages request.

    Anthropic has no `system` role inside `messages`; every system message
    is pulled out and joined (in order) into the top-level `system` string.
    Anthropic also requires `max_tokens`, which OpenAI callers may omit.
    `temperature` is dropped: current Claude models reject non-default values
    with a 400.
    """
    system_parts = []
    messages = []
    for message in openai_request["messages"]:
        if message["role"] == "system":
            system_parts.append(message["content"])
        else:
            messages.append({"role": message["role"], "content": message["content"]})

    result: dict[str, Any] = {
        "model": openai_request["model"],
        "messages": messages,
        "max_tokens": openai_request.get("max_tokens") or DEFAULT_MAX_TOKENS,
    }
    if system_parts:
        result["system"] = "\n\n".join(system_parts)
    if "stop" in openai_request and openai_request["stop"] is not None:
        stop = openai_request["stop"]
        result["stop_sequences"] = stop if isinstance(stop, list) else [stop]

    return result


def from_anthropic(anthropic_response: dict[str, Any], model: str) -> dict[str, Any]:
    """Anthropic Messages response -> OpenAI chat-completion response shape."""
    text = "".join(
        block.get("text", "")
        for block in anthropic_response.get("content", [])
        if block.get("type") == "text"
    )
    usage = anthropic_response.get("usage", {})
    prompt_tokens = usage.get("input_tokens", 0)
    completion_tokens = usage.get("output_tokens", 0)
    finish_reason = _STOP_REASON_TO_FINISH_REASON.get(anthropic_response.get("stop_reason"), "stop")

    return {
        "id": anthropic_response.get("id", ""),
        "object": "chat.completion",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }
