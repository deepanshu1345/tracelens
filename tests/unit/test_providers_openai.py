import json

import httpx
import pytest
import respx

from tracelens.providers import OpenAIProvider, UpstreamError

URL = "https://upstream.test/v1/chat/completions"
PAYLOAD = {
    "model": "gpt-4o-mini",
    "messages": [{"role": "user", "content": "secret question"}],
    "stream": False,
    "temperature": 0.2,
}
COMPLETION = {
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "created": 1,
    "model": "gpt-4o-mini",
    "choices": [
        {"index": 0, "message": {"role": "assistant", "content": "Hi"}, "finish_reason": "stop"}
    ],
    "usage": {"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
}


@pytest.fixture
async def provider():
    provider = OpenAIProvider("sk-test-key", base_url="https://upstream.test/v1/")
    yield provider
    await provider.aclose()


@respx.mock
async def test_the_payload_and_key_are_sent_and_the_response_returned_unchanged(provider):
    route = respx.post(URL).respond(200, json=COMPLETION)

    assert await provider.complete(PAYLOAD) == COMPLETION

    request = route.calls.last.request
    assert json.loads(request.content) == PAYLOAD
    assert request.headers["authorization"] == "Bearer sk-test-key"


@respx.mock
async def test_an_error_keeps_the_status_and_code_but_not_the_message(provider):
    respx.post(URL).respond(
        429,
        json={
            "error": {
                "message": "Rejected 'secret question' for key sk-test-key",
                "type": "rate_limit_error",
                "code": "rate_limit_exceeded",
            }
        },
    )

    with pytest.raises(UpstreamError) as caught:
        await provider.complete(PAYLOAD)

    assert caught.value.status_code == 429
    assert caught.value.reason == "rate_limit_exceeded"
    assert "secret question" not in str(caught.value)
    assert "sk-test-key" not in str(caught.value)


@pytest.mark.parametrize("body", ["<html>Bad gateway</html>", "[]", '{"error": "down"}', "null"])
@respx.mock
async def test_an_error_body_of_any_shape_still_raises_upstream_error(provider, body):
    respx.post(URL).respond(502, text=body)

    with pytest.raises(UpstreamError) as caught:
        await provider.complete(PAYLOAD)

    assert caught.value.status_code == 502


@pytest.mark.parametrize("body", ["not json", "[]", "{}", '{"choices": null}'])
@respx.mock
async def test_a_200_without_choices_is_an_upstream_error(provider, body):
    respx.post(URL).respond(200, text=body)

    with pytest.raises(UpstreamError):
        await provider.complete(PAYLOAD)


@pytest.mark.parametrize(
    ("failure", "reason"),
    [(httpx.ReadTimeout, "timed out"), (httpx.ConnectError, "could not be reached")],
)
@respx.mock
async def test_network_failures_have_no_status(provider, failure, reason):
    respx.post(URL).mock(side_effect=failure)

    with pytest.raises(UpstreamError) as caught:
        await provider.complete(PAYLOAD)

    assert caught.value.reason == reason
    assert caught.value.status_code is None


@respx.mock
async def test_without_a_key_no_authorization_header_is_sent():
    """An empty bearer token is an illegal header, so the request would never leave."""
    route = respx.post(URL).respond(200, json=COMPLETION)
    provider = OpenAIProvider("", base_url="https://upstream.test/v1")

    await provider.complete(PAYLOAD)
    await provider.aclose()

    assert "authorization" not in route.calls.last.request.headers


def test_keeps_enough_connections_alive_to_avoid_reconnecting(monkeypatch):
    seen = {}
    real_client = httpx.AsyncClient

    def capture(**kwargs):
        seen.update(kwargs)
        return real_client(**kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", capture)
    OpenAIProvider("key")
    assert seen["limits"].max_keepalive_connections >= 50
