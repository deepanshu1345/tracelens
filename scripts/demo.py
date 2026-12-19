"""Show masking, fallback and usage logging over real HTTP, with no API key.

Two local stand-ins play the providers. Their replies only echo what they
received, so the demo shows the gateway's behaviour, not a model's.
"""

from __future__ import annotations

import argparse
import socket
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn
import yaml
from fastapi import FastAPI, HTTPException

from tracelens.api.main import create_app
from tracelens.api.store import CallStore
from tracelens.providers import (
    FakeProvider,
    FallbackProvider,
    MaskingProvider,
    OpenAIProvider,
    Route,
)

PRICES = Path(__file__).resolve().parents[1] / "config" / "prices.yaml"


class Upstream:
    """Two provider endpoints that can be switched off and remember what reached them."""

    def __init__(self):
        self.down: set[str] = set()
        self.received: list[tuple[str, str]] = []
        self.app = FastAPI()

        @self.app.post("/{name}/v1/chat/completions")
        async def chat(name: str, payload: dict) -> dict:
            self.received.append((name, payload["messages"][-1]["content"]))
            if name in self.down:
                raise HTTPException(status_code=503)
            return await FakeProvider().complete(payload)


def serve(app: FastAPI, port: int) -> None:
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise SystemExit(f"Could not listen on port {port}. Try --port with another number.")
        time.sleep(0.05)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--once", action="store_true", help="exit instead of serving the dashboard")
    args = parser.parse_args()

    upstream, upstream_port = Upstream(), free_port()
    serve(upstream.app, upstream_port)

    def provider(name: str) -> OpenAIProvider:
        return OpenAIProvider("demo", f"http://127.0.0.1:{upstream_port}/{name}/v1", name=name)

    with tempfile.TemporaryDirectory() as folder:
        routes = [Route(provider("primary")), Route(provider("backup"), model="gpt-4o-mini")]
        gateway = create_app(
            provider=MaskingProvider(FallbackProvider(routes)),
            store=CallStore(Path(folder) / "demo.sqlite3"),
            prices=yaml.safe_load(PRICES.read_text()),
        )
        serve(gateway, args.port)
        base = f"http://127.0.0.1:{args.port}"

        def ask(title: str, text: str, down: tuple[str, ...] = ()) -> None:
            upstream.down, upstream.received = set(down), []
            response = httpx.post(
                f"{base}/v1/chat/completions",
                json={"model": "gpt-4o", "messages": [{"role": "user", "content": text}]},
            )
            print(f"\n== {title}\n  app sent:       {text}")
            for name, content in upstream.received:
                outcome = "503" if name in upstream.down else "200"
                print(f"  {name + ' saw:':<15} {content}  [{outcome}]")
            if response.is_success:
                body = response.json()
                print(f"  app got back:   {body['choices'][0]['message']['content']}")
                print(f"  gateway notes:  {body['tracelens']}")
            else:
                print(f"  app got back:   HTTP {response.status_code} {response.json()['detail']}")

        ask(
            "1. Personal data is masked on the way out and restored on the way back",
            "Refund asha@example.com, phone 9876543210, card 4111111111111111",
        )
        ask(
            "2. A 16-digit order number that fails the card checksum is left alone",
            "Where is order 4111111111111112?",
        )
        ask(
            "3. The primary is down: one retry, then the backup answers",
            "Summarise the ticket from asha@example.com",
            down=("primary",),
        )
        ask("4. Everything is down: a clean error, still logged", "Hello?", ("primary", "backup"))

        print("\n== Usage log")
        usage = httpx.get(f"{base}/usage").json()
        for row in usage["models"]:
            print(
                f"  {row['model']:<12} {row['provider']:<8} calls={row['calls']} "
                f"errors={row['errors']} fallbacks={row['fallbacks']} "
                f"cost_usd={row['cost_usd'] or 0:.6f}"
            )
        print(f"  masked: {usage['pii_masked']}")

        if not args.once:
            print(f"\nDashboard: {base}  (Ctrl-C to stop)", flush=True)
            try:
                threading.Event().wait()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
