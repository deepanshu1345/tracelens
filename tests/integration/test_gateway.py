"""Exercise the gateway with a fake upstream and a disposable SQLite database."""

import sqlite3

import httpx
import pytest

from tracelens.api.main import create_app
from tracelens.api.store import CallStore
from tracelens.providers import FallbackProvider, MaskingProvider, Route, UpstreamError


class FakeProvider:
    name = "fake"

    async def complete(self, payload):
        return {
            "id": "test-response",
            "object": "chat.completion",
            "model": payload["model"],
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "reply-secret"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        }


class FailingProvider:
    name = "fake"

    async def complete(self, payload):
        raise RuntimeError("provider-secret")


@pytest.mark.asyncio
async def test_completion_tracks_usage_without_recording_message_bodies(tmp_path):
    path = tmp_path / "calls.sqlite3"
    app = create_app(
        provider=FakeProvider(),
        store=CallStore(path),
        prices={"test-model": {"input_per_million": 2.0, "output_per_million": 4.0}},
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "prompt-secret"}],
            },
        )
        assert response.status_code == 200
        assert response.json()["choices"][0]["message"]["content"] == "reply-secret"
        usage = (await client.get("/usage")).json()["models"][0]
        assert usage["calls"] == 1 and usage["errors"] == 0
        assert usage["prompt_tokens"] == 100 and usage["completion_tokens"] == 50
        assert usage["cost_usd"] == pytest.approx(0.0004)
        assert (await client.get("/")).status_code == 200
    raw = path.read_bytes()
    assert b"prompt-secret" not in raw and b"reply-secret" not in raw
    with sqlite3.connect(path) as db:
        assert db.execute("select status from call_logs").fetchone()[0] == "ok"


@pytest.mark.asyncio
async def test_failures_are_logged_without_exposing_provider_error(tmp_path):
    app = create_app(provider=FailingProvider(), store=CallStore(tmp_path / "calls.sqlite3"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/v1/chat/completions",
            json={"model": "unknown", "messages": [{"role": "user", "content": "private"}]},
        )
        assert response.status_code == 502
        assert "provider-secret" not in response.text
        row = (await client.get("/usage")).json()["models"][0]
        assert row["calls"] == 1 and row["errors"] == 1 and row["cost_usd"] is None


@pytest.mark.asyncio
async def test_streaming_is_explicitly_rejected(tmp_path):
    app = create_app(provider=FakeProvider(), store=CallStore(tmp_path / "calls.sqlite3"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/v1/chat/completions",
            json={
                "model": "test",
                "stream": True,
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
        assert response.status_code == 400
        assert (await client.get("/usage")).json() == {"models": [], "pii_masked": {}}


@pytest.mark.asyncio
async def test_a_fallback_is_logged_and_priced_as_the_model_that_answered(tmp_path):
    class DownProvider:
        name = "primary"

        async def complete(self, payload):
            raise UpstreamError(self.name, "failed", 503)

    path = tmp_path / "calls.sqlite3"
    app = create_app(
        provider=MaskingProvider(
            FallbackProvider([Route(DownProvider()), Route(FakeProvider(), model="backup-model")])
        ),
        store=CallStore(path),
        prices={
            "big-model": {"input_per_million": 1000.0, "output_per_million": 1000.0},
            "backup-model": {"input_per_million": 2.0, "output_per_million": 4.0},
        },
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for content in ("I am bob@example.com", "bob@example.com or 9876543210"):
            response = await client.post(
                "/v1/chat/completions",
                json={"model": "big-model", "messages": [{"role": "user", "content": content}]},
            )
            assert response.status_code == 200
        usage = (await client.get("/usage")).json()

    (row,) = usage["models"]
    assert (row["model"], row["provider"]) == ("backup-model", "fake")
    assert (row["calls"], row["errors"], row["fallbacks"]) == (2, 0, 2)
    assert row["cost_usd"] == pytest.approx(0.0008)
    assert usage["pii_masked"] == {"EMAIL": 2, "MOBILE": 1}
    assert b"bob@example.com" not in path.read_bytes()
