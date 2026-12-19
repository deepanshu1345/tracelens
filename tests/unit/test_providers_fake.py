from tracelens.providers import FakeProvider

PAYLOAD = {
    "model": "gpt-4o-mini",
    "messages": [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "Say hello"},
    ],
}


async def test_the_same_request_always_gets_the_same_response():
    assert await FakeProvider().complete(PAYLOAD) == await FakeProvider().complete(PAYLOAD)


async def test_a_different_request_gets_a_different_id():
    other = {**PAYLOAD, "model": "gpt-4o"}

    first, second = await FakeProvider().complete(PAYLOAD), await FakeProvider().complete(other)

    assert first["id"] != second["id"]


async def test_the_response_has_the_chat_completion_shape():
    response = await FakeProvider().complete(PAYLOAD)

    assert response["object"] == "chat.completion"
    assert response["model"] == "gpt-4o-mini"
    assert response["choices"][0]["message"]["content"] == "Fake reply to: Say hello"
    assert response["usage"] == {"prompt_tokens": 4, "completion_tokens": 5, "total_tokens": 9}
