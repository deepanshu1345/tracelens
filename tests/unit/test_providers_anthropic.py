"""OpenAI <-> Anthropic format translation.

`samples/anthropic_messages_response.json` is hand-built to match
Anthropic's publicly documented Messages API response shape exactly (field
names, nesting, `usage` keys) -- it is not a literal network capture, since
this environment has no Anthropic API key to make a real call and record
one. If the documented shape ever changes, this fixture needs updating by
hand too; that's a known limitation of recording a shape instead of a call.
"""

from __future__ import annotations

import json
from pathlib import Path

from tracelens.providers.anthropic import DEFAULT_MAX_TOKENS, from_anthropic, to_anthropic

SAMPLES = Path(__file__).parent / "samples"


def _load(name: str) -> dict:
    return json.loads((SAMPLES / name).read_text())


def test_a_system_message_moves_to_the_top_level_system_field():
    request = to_anthropic(
        {
            "model": "claude-sonnet-5-5",
            "messages": [
                {"role": "system", "content": "You are terse."},
                {"role": "user", "content": "Hi"},
            ],
        }
    )

    assert request["system"] == "You are terse."
    assert request["messages"] == [{"role": "user", "content": "Hi"}]


def test_multiple_system_messages_are_joined_in_order():
    request = to_anthropic(
        {
            "model": "claude-sonnet-5-5",
            "messages": [
                {"role": "system", "content": "First rule."},
                {"role": "system", "content": "Second rule."},
                {"role": "user", "content": "Hi"},
            ],
        }
    )

    assert request["system"] == "First rule.\n\nSecond rule."


def test_no_system_message_means_no_system_field():
    request = to_anthropic(
        {"model": "claude-sonnet-5-5", "messages": [{"role": "user", "content": "Hi"}]}
    )

    assert "system" not in request


def test_a_missing_max_tokens_gets_the_documented_default():
    request = to_anthropic(
        {"model": "claude-sonnet-5-5", "messages": [{"role": "user", "content": "Hi"}]}
    )

    assert request["max_tokens"] == DEFAULT_MAX_TOKENS


def test_an_explicit_max_tokens_is_passed_through():
    request = to_anthropic(
        {
            "model": "claude-sonnet-5-5",
            "messages": [{"role": "user", "content": "Hi"}],
            "max_tokens": 50,
        }
    )

    assert request["max_tokens"] == 50


def test_stop_is_mapped_and_temperature_is_dropped():
    request = to_anthropic(
        {
            "model": "claude-sonnet-5-5",
            "messages": [{"role": "user", "content": "Hi"}],
            "temperature": 0.2,
            "stop": "\n",
        }
    )

    assert "temperature" not in request
    assert request["stop_sequences"] == ["\n"]


def test_a_stop_list_is_passed_through_as_is():
    request = to_anthropic(
        {
            "model": "claude-sonnet-5-5",
            "messages": [{"role": "user", "content": "Hi"}],
            "stop": ["\n", "END"],
        }
    )

    assert request["stop_sequences"] == ["\n", "END"]


def test_user_and_assistant_roles_pass_through_unchanged():
    request = to_anthropic(
        {
            "model": "claude-sonnet-5-5",
            "messages": [
                {"role": "user", "content": "Hi"},
                {"role": "assistant", "content": "Hello"},
                {"role": "user", "content": "How are you?"},
            ],
        }
    )

    assert [m["role"] for m in request["messages"]] == ["user", "assistant", "user"]


def test_an_anthropic_response_converts_to_the_openai_shape():
    sample = _load("anthropic_messages_response.json")

    response = from_anthropic(sample, model="claude-sonnet-5-5")

    assert response["object"] == "chat.completion"
    assert response["model"] == "claude-sonnet-5-5"
    assert response["choices"][0]["message"] == {
        "role": "assistant",
        "content": "The capital of France is Paris.",
    }
    assert response["choices"][0]["finish_reason"] == "stop"
    assert response["usage"] == {
        "prompt_tokens": 14,
        "completion_tokens": 8,
        "total_tokens": 22,
    }


def test_max_tokens_stop_reason_maps_to_length_finish_reason():
    sample = _load("anthropic_messages_response.json")
    sample["stop_reason"] = "max_tokens"

    response = from_anthropic(sample, model="claude-sonnet-5-5")

    assert response["choices"][0]["finish_reason"] == "length"


def test_a_refusal_maps_to_content_filter():
    sample = _load("anthropic_messages_response.json")
    sample["stop_reason"] = "refusal"

    response = from_anthropic(sample, model="claude-sonnet-5-5")

    assert response["choices"][0]["finish_reason"] == "content_filter"


def test_multiple_text_blocks_are_concatenated():
    sample = _load("anthropic_messages_response.json")
    sample["content"] = [
        {"type": "text", "text": "Part one. "},
        {"type": "text", "text": "Part two."},
    ]

    response = from_anthropic(sample, model="claude-sonnet-5-5")

    assert response["choices"][0]["message"]["content"] == "Part one. Part two."
