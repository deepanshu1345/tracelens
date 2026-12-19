"""A small non-streaming gateway with metadata-only usage logging."""

from __future__ import annotations

import math
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Protocol

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from tracelens.api.store import CallStore


class Provider(Protocol):
    name: str

    async def complete(self, payload: dict) -> dict: ...


class UnconfiguredProvider:
    name = "unconfigured"

    async def complete(self, payload: dict) -> dict:
        raise RuntimeError("No provider configured")


class Message(BaseModel):
    model_config = ConfigDict(extra="allow")
    role: str
    content: str


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    model: str = Field(min_length=1, max_length=200)
    messages: list[Message] = Field(min_length=1)
    stream: bool = False


def _tokens(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def create_app(
    provider: Provider | None = None,
    store: CallStore | None = None,
    prices: dict[str, dict[str, float]] | None = None,
) -> FastAPI:
    selected_provider = provider or UnconfiguredProvider()

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            close = getattr(selected_provider, "aclose", None)
            if close is not None:
                await close()

    app = FastAPI(
        title="TraceLens",
        description="Local non-streaming gateway and usage view",
        lifespan=lifespan,
    )
    app.state.provider = selected_provider
    app.state.store = store or CallStore(Path("tracelens.sqlite3"))
    app.state.prices = prices or {}

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "provider": app.state.provider.name}

    @app.get("/usage")
    async def usage() -> dict:
        store = app.state.store
        return {"models": store.usage(), "pii_masked": store.pii_masked()}

    @app.get("/")
    async def dashboard() -> FileResponse:
        return FileResponse(Path(__file__).resolve().parents[1] / "templates" / "index.html")

    @app.post("/v1/chat/completions")
    async def chat(request: ChatRequest) -> dict:
        if request.stream:
            raise HTTPException(
                status_code=400, detail="Streaming is not supported in this version"
            )
        provider = app.state.provider
        started = time.perf_counter()
        prompt_tokens = completion_tokens = None
        cost = None
        meta: dict = {}
        status = "error"
        try:
            response = await provider.complete(request.model_dump(exclude_none=True))
            if not isinstance(response, dict) or not isinstance(response.get("choices"), list):
                raise ValueError("Provider returned an invalid completion")
            usage = response.get("usage") or {}
            if not isinstance(usage, dict):
                raise ValueError("Provider returned invalid usage")
            prompt_tokens = _tokens(usage.get("prompt_tokens"))
            completion_tokens = _tokens(usage.get("completion_tokens"))
            meta = response.get("tracelens") or {}
            rates = app.state.prices.get(meta.get("model", request.model))
            if rates and prompt_tokens is not None and completion_tokens is not None:
                amount = (
                    prompt_tokens * rates["input_per_million"]
                    + completion_tokens * rates["output_per_million"]
                ) / 1_000_000
                if math.isfinite(amount) and amount >= 0:
                    cost = amount
            status = "ok"
            return response
        except Exception as exc:
            raise HTTPException(status_code=502, detail="Upstream provider failed") from exc
        finally:
            app.state.store.record(
                model=meta.get("model", request.model),
                provider=meta.get("provider", provider.name),
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cost_usd=cost,
                latency_ms=(time.perf_counter() - started) * 1000,
                status=status,
                fallback_count=meta.get("fallback_count", 0),
                pii_masked=meta.get("pii_masked", {}),
            )

    return app
