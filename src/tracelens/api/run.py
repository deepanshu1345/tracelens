"""Local application entry point. The fake provider is the default."""

from __future__ import annotations

import math
import os
from pathlib import Path

import yaml

from tracelens.api.main import create_app
from tracelens.api.store import CallStore
from tracelens.providers import (
    FakeProvider,
    FallbackProvider,
    MaskingProvider,
    OpenAIProvider,
    Route,
)
from tracelens.providers.openai import DEFAULT_BASE_URL


def _load_prices(path: str | None) -> dict[str, dict[str, float]]:
    if not path:
        return {}
    values = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(values, dict):
        raise ValueError("Price file must contain a model-to-rates mapping")
    prices = {}
    for model, rates in values.items():
        if not isinstance(model, str) or not isinstance(rates, dict):
            raise ValueError("Invalid model or rates in price file")
        converted = {}
        for field in ("input_per_million", "output_per_million"):
            value = rates.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{model}: {field} must be a number")
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{model}: {field} must be finite and non-negative")
            converted[field] = float(value)
        prices[model] = converted
    return prices


def build_app():
    choice = os.environ.get("TRACELENS_PROVIDER", "fake").lower()
    if choice == "fake":
        provider = FakeProvider()
    elif choice == "openai":
        key = os.environ.get("OPENAI_API_KEY", "")
        if not key:
            raise ValueError("OPENAI_API_KEY is required when TRACELENS_PROVIDER=openai")
        provider = OpenAIProvider(key, base_url=os.environ.get("OPENAI_BASE_URL", DEFAULT_BASE_URL))
    else:
        raise ValueError("TRACELENS_PROVIDER must be fake or openai")
    routes = [Route(provider)]
    if fallback_url := os.environ.get("TRACELENS_FALLBACK_BASE_URL"):
        backup = OpenAIProvider(
            os.environ.get("TRACELENS_FALLBACK_API_KEY", ""),
            base_url=fallback_url,
            name="fallback",
        )
        routes.append(Route(backup, model=os.environ.get("TRACELENS_FALLBACK_MODEL")))
    database = Path(os.environ.get("TRACELENS_DB_PATH", "tracelens.sqlite3"))
    return create_app(
        provider=MaskingProvider(FallbackProvider(routes)),
        store=CallStore(database),
        prices=_load_prices(os.environ.get("TRACELENS_PRICES_FILE")),
    )


app = build_app()
