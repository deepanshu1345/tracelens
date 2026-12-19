"""Try providers in order until one answers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tracelens.providers.errors import UpstreamError

ATTEMPTS_PER_ROUTE = 2


@dataclass(frozen=True, slots=True)
class Route:
    provider: Any
    # The fallback target rarely serves the same model id; None keeps the caller's.
    model: str | None = None


class FallbackProvider:
    def __init__(self, routes: list[Route]):
        self._routes = routes
        self.name = routes[0].provider.name

    async def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        last_error: UpstreamError | None = None
        for position, route in enumerate(self._routes):
            model = route.model or payload["model"]
            for _ in range(ATTEMPTS_PER_ROUTE):
                try:
                    response = await route.provider.complete({**payload, "model": model})
                except UpstreamError as exc:
                    if _is_rejected_request(exc):
                        raise
                    last_error = exc
                else:
                    return {
                        **response,
                        "tracelens": {
                            "provider": route.provider.name,
                            "model": model,
                            "fallback_count": position,
                        },
                    }
        raise last_error

    async def aclose(self) -> None:
        for route in self._routes:
            close = getattr(route.provider, "aclose", None)
            if close is not None:
                await close()


def _is_rejected_request(error: UpstreamError) -> bool:
    """A 4xx means this request is wrong, so another provider would not help. 429 is load."""
    status = error.status_code
    return status is not None and 400 <= status < 500 and status != 429
