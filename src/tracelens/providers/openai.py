"""Non-streaming client for any OpenAI-compatible chat-completions endpoint."""

from __future__ import annotations

from typing import Any

import httpx

from tracelens.providers.errors import UpstreamError

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_TIMEOUT = httpx.Timeout(60.0, connect=5.0)
# httpx keeps only 20 idle connections by default, so with 50 requests in
# flight 30 of them opened a new connection each time. Keeping 50 cut the
# gateway's added latency at 50 users from about 52 ms to 2 ms; keeping 100
# or more made it slower at 200 users. Measured in docs/results.md.
DEFAULT_LIMITS = httpx.Limits(max_connections=100, max_keepalive_connections=50)


class OpenAIProvider:
    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        timeout: httpx.Timeout | float = DEFAULT_TIMEOUT,
        name: str = "openai",
        limits: httpx.Limits = DEFAULT_LIMITS,
    ):
        self.name = name
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(headers=headers, timeout=timeout, limits=limits)

    async def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self._client.post(self._url, json=payload)
        except httpx.TimeoutException as exc:
            raise UpstreamError(self.name, "timed out") from exc
        except httpx.RequestError as exc:
            raise UpstreamError(self.name, "could not be reached") from exc

        if not response.is_success:
            raise UpstreamError(self.name, _error_code(response), response.status_code)

        try:
            body = response.json()
        except ValueError as exc:
            raise UpstreamError(
                self.name, "returned a body that is not JSON", response.status_code
            ) from exc
        if not isinstance(body, dict) or not isinstance(body.get("choices"), list):
            raise UpstreamError(self.name, "returned no choices", response.status_code)
        return body

    async def aclose(self) -> None:
        await self._client.aclose()


def _error_code(response: httpx.Response) -> str:
    try:
        error = response.json()["error"]
        return str(error.get("code") or error.get("type") or "request failed")
    except (ValueError, KeyError, TypeError, AttributeError):
        return "request failed"
