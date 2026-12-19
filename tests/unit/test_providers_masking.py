import pytest

from tracelens.providers import (
    FakeProvider,
    FallbackProvider,
    MaskingProvider,
    Route,
    UpstreamError,
)


class Recording(FakeProvider):
    def __init__(self):
        self.seen = None

    async def complete(self, payload):
        self.seen = payload
        return await super().complete(payload)


def _payload(*contents):
    return {"model": "m", "messages": [{"role": "user", "content": c} for c in contents]}


async def test_the_provider_sees_placeholders_and_the_caller_gets_the_values_back():
    inner = Recording()

    response = await MaskingProvider(inner).complete(_payload("Mail bob@example.com"))

    assert inner.seen["messages"][0]["content"] == "Mail <EMAIL_1>"
    content = response["choices"][0]["message"]["content"]
    assert content == "Fake reply to: Mail bob@example.com"


async def test_values_in_different_messages_never_share_a_placeholder():
    inner = Recording()

    response = await MaskingProvider(inner).complete(
        _payload("I am bob@example.com", "Write to carol@example.com")
    )

    assert [m["content"] for m in inner.seen["messages"]] == [
        "I am <EMAIL_1>",
        "Write to <EMAIL_2>",
    ]
    assert "carol@example.com" in response["choices"][0]["message"]["content"]


async def test_metadata_has_counts_but_no_values():
    response = await MaskingProvider(FakeProvider()).complete(
        _payload("bob@example.com and 9876543210", "carol@example.com")
    )

    assert response["tracelens"] == {"pii_masked": {"EMAIL": 2, "MOBILE": 1}}


async def test_the_callers_payload_is_not_modified():
    payload = _payload("Mail bob@example.com")

    await MaskingProvider(FakeProvider()).complete(payload)

    assert payload == _payload("Mail bob@example.com")


@pytest.mark.parametrize("message", [None, {"role": "assistant", "content": None}])
async def test_a_choice_without_text_is_passed_through(message):
    class NoText(FakeProvider):
        async def complete(self, payload):
            return {"choices": [{"index": 0, "message": message}]}

    response = await MaskingProvider(NoText()).complete(_payload("hi"))

    assert response["choices"] == [{"index": 0, "message": message}]


async def test_the_backup_also_sees_only_masked_text():
    class Down(Recording):
        async def complete(self, payload):
            self.seen = payload
            raise UpstreamError("down", "failed", 503)

    down, backup = Down(), Recording()
    gateway = MaskingProvider(FallbackProvider([Route(down), Route(backup)]))

    response = await gateway.complete(_payload("Mail bob@example.com"))

    for provider in (down, backup):
        assert "bob@example.com" not in str(provider.seen)
    assert response["tracelens"]["fallback_count"] == 1
    assert response["tracelens"]["pii_masked"] == {"EMAIL": 1}
