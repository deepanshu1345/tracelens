"""Measure the gateway's added latency and its fallback success rate.

A mock upstream answers every request after a fixed delay (200 ms by default)
and can fail a share of them with a 500. The mock and the gateway each run in
their own process under uvicorn; this process is the load client. Users are
closed-loop: each sends a request, waits for the answer, then sends the next.

Everything runs on one machine, so the client, gateway and mock share CPUs.
The direct-to-mock run is measured under the same conditions, and overhead is
the difference between the two.

The load client speaks HTTP/1.1 over plain sockets, one keep-alive connection
per user. An httpx client was tried first and could not drive 200 users: on
this machine it managed 87 requests/s against a mock that serves 981.

    uv run python scripts/load_test.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
REQUEST_TIMEOUT = 30.0
PAYLOAD = {
    "model": "gpt-4o-mini",
    "messages": [
        {"role": "system", "content": "You are a support assistant. Answer briefly."},
        {
            "role": "user",
            "content": (
                "My order arrived damaged and the box was open. I paid by card and "
                "want a refund or a replacement, whichever is faster. Please send "
                "the return label to asha.k@example.com and tell me what to do "
                "with the damaged item."
            ),
        },
    ],
}
COMPLETION = json.dumps(
    {
        "id": "chatcmpl-mock",
        "object": "chat.completion",
        "created": 0,
        "model": "gpt-4o-mini",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "A label is on its way."},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 62, "completion_tokens": 7, "total_tokens": 69},
    }
).encode()


def mock_upstream(delay: float, fail_rate: float, seed: int):
    """A minimal ASGI app, so the mock itself adds as little as possible."""
    rng = random.Random(seed)

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                else:
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        more = True
        while more:
            more = (await receive()).get("more_body", False)
        if scope["path"] == "/health":
            status, body = 200, b"{}"
        else:
            await asyncio.sleep(delay)
            if rng.random() < fail_rate:
                status, body = 500, b'{"error": {"code": "server_error"}}'
            else:
                status, body = 200, COMPLETION
        headers = [(b"content-type", b"application/json")]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    return app


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start(args: list[str], env: dict | None = None) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, *args], cwd=ROOT, env={**os.environ, **(env or {})})


def start_mock(fail_rate: float, delay: float, seed: int) -> tuple[subprocess.Popen, str]:
    port = free_port()
    proc = start(
        [__file__, "mock", "--port", str(port), "--delay", str(delay)]
        + ["--fail-rate", str(fail_rate), "--seed", str(seed)]
    )
    return proc, f"http://127.0.0.1:{port}"


def start_gateway(upstream: str, db: Path, backup: str | None = None, workers: int = 1):
    port = free_port()
    env = {
        "TRACELENS_PROVIDER": "openai",
        "OPENAI_API_KEY": "load-test",
        "OPENAI_BASE_URL": f"{upstream}/v1",
        "TRACELENS_DB_PATH": str(db),
    }
    if backup:
        env["TRACELENS_FALLBACK_BASE_URL"] = f"{backup}/v1"
    args = [
        "-m",
        "uvicorn",
        "tracelens.api.run:app",
        "--port",
        str(port),
    ]
    if workers > 1:
        args += ["--workers", str(workers)]
    proc = start([*args, "--log-level", "error", "--no-access-log"], env)
    return proc, f"http://127.0.0.1:{port}"


def wait_until_up(base: str) -> None:
    for _ in range(200):
        try:
            if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.05)
    raise RuntimeError(f"{base} did not start")


class Connection:
    """One keep-alive HTTP/1.1 connection that posts PAYLOAD and returns the status."""

    def __init__(self, url: str):
        rest = url.removeprefix("http://")
        hostport, _, path = rest.partition("/")
        self.host, port = hostport.split(":")
        self.port = int(port)
        body = json.dumps(PAYLOAD).encode()
        self.request = (
            f"POST /{path} HTTP/1.1\r\nHost: {hostport}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n"
        ).encode() + body
        self.reader = self.writer = None

    async def post(self) -> int | str:
        try:
            return await asyncio.wait_for(self._post(), REQUEST_TIMEOUT)
        except TimeoutError:
            self.close()
            return "timeout"

    async def _post(self) -> int | str:
        for _ in range(2):
            try:
                if self.writer is None:
                    self.reader, self.writer = await asyncio.open_connection(self.host, self.port)
                self.writer.write(self.request)
                await self.writer.drain()
                return await self._read_response()
            except (ConnectionError, asyncio.IncompleteReadError):
                self.close()
        return "error"

    async def _read_response(self) -> int:
        head = (await self.reader.readuntil(b"\r\n\r\n")).decode("latin-1")
        status = int(head.split(" ", 2)[1])
        headers = {
            name.strip().lower(): value.strip()
            for name, _, value in (line.partition(":") for line in head.split("\r\n")[1:])
        }
        if "content-length" in headers:
            await self.reader.readexactly(int(headers["content-length"]))
        else:
            while size := int((await self.reader.readuntil(b"\r\n")).strip(), 16):
                await self.reader.readexactly(size + 2)
            await self.reader.readexactly(2)
        if headers.get("connection", "").lower() == "close":
            self.close()
        return status

    def close(self) -> None:
        if self.writer is not None:
            self.writer.close()
        self.reader = self.writer = None


async def closed_loop(
    url: str, users: int, duration: float, warmup: float
) -> tuple[list[float], Counter]:
    latencies: list[float] = []
    statuses: Counter = Counter()
    measure_from = time.perf_counter() + warmup
    stop_at = measure_from + duration

    async def user() -> None:
        conn = Connection(url)
        while (began := time.perf_counter()) < stop_at:
            status = await conn.post()
            if began >= measure_from:
                latencies.append(time.perf_counter() - began)
                statuses[status] += 1
        conn.close()

    await asyncio.gather(*(user() for _ in range(users)))
    return latencies, statuses


async def fixed_count(url: str, users: int, total: int) -> Counter:
    statuses: Counter = Counter()
    remaining = iter(range(total))

    async def user() -> None:
        conn = Connection(url)
        for _ in remaining:
            statuses[await conn.post()] += 1
        conn.close()

    await asyncio.gather(*(user() for _ in range(users)))
    return statuses


def pct(values: list[float], q: float) -> float:
    return statistics.quantiles(values, n=100, method="inclusive")[q - 1] * 1000


def overhead(args) -> None:
    print(
        f"Mock upstream delay {args.delay * 1000:.0f} ms, {args.duration:.0f} s per run, "
        f"{args.workers} gateway worker process(es)\n"
    )
    print("| Users | Path | Requests | Req/s | p50 ms | p95 ms | p99 ms | Errors |")
    print("|---:|---|---:|---:|---:|---:|---:|---:|")
    rows = []
    for users in args.users:
        mock, upstream = start_mock(0.0, args.delay, seed=1)
        with tempfile.TemporaryDirectory() as tmp:
            gateway, base = start_gateway(
                upstream, Path(tmp) / "calls.sqlite3", workers=args.workers
            )
            try:
                wait_until_up(upstream)
                wait_until_up(base)
                for path, url in (
                    ("direct", f"{upstream}/v1/chat/completions"),
                    ("gateway", f"{base}/v1/chat/completions"),
                ):
                    lat, statuses = asyncio.run(closed_loop(url, users, args.duration, args.warmup))
                    errors = sum(n for s, n in statuses.items() if s != 200)
                    p50, p95, p99 = pct(lat, 50), pct(lat, 95), pct(lat, 99)
                    rows.append((users, path, p50, p95))
                    print(
                        f"| {users} | {path} | {len(lat)} | {len(lat) / args.duration:.0f} "
                        f"| {p50:.1f} | {p95:.1f} | {p99:.1f} | {errors} |",
                        flush=True,
                    )
            finally:
                for proc in (gateway, mock):
                    proc.terminate()
                    proc.wait()
    print("\n| Users | Added at p50 ms | Added at p95 ms |")
    print("|---:|---:|---:|")
    for users in args.users:
        direct = next(r for r in rows if r[:2] == (users, "direct"))
        via = next(r for r in rows if r[:2] == (users, "gateway"))
        print(f"| {users} | {via[2] - direct[2]:.1f} | {via[3] - direct[3]:.1f} |")


def fallback(args) -> None:
    total, users, rate = args.fallback_requests, 50, args.fail_rate
    print(f"\n{total} requests, {users} users, each upstream failing {rate:.0%} of calls\n")
    print("| Setup | Succeeded | Failed | Success rate | Expected | Answered by backup |")
    print("|---|---:|---:|---:|---:|---:|")
    for label, with_backup, expected in (
        ("Primary only, 2 attempts", False, 1 - rate**2),
        ("Primary + backup, 2 attempts each", True, 1 - rate**4),
    ):
        primary, primary_url = start_mock(rate, args.delay, seed=2)
        backup, backup_url = start_mock(rate, args.delay, seed=3) if with_backup else (None, None)
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "calls.sqlite3"
            gateway, base = start_gateway(primary_url, db, backup_url)
            try:
                for url in filter(None, (primary_url, backup_url, base)):
                    wait_until_up(url)
                statuses = asyncio.run(fixed_count(f"{base}/v1/chat/completions", users, total))
                with sqlite3.connect(db) as conn:
                    (via_backup,) = conn.execute(
                        "select count(*) from call_logs where status = 'ok' "
                        "and provider = 'fallback'"
                    ).fetchone()
            finally:
                for proc in filter(None, (gateway, primary, backup)):
                    proc.terminate()
                    proc.wait()
        ok = statuses[200]
        print(
            f"| {label} | {ok} | {total - ok} | {ok / total:.1%} | {expected:.1%} | {via_backup} |",
            flush=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")
    mock = sub.add_parser("mock", help="run the mock upstream (used internally)")
    mock.add_argument("--port", type=int, required=True)
    mock.add_argument("--delay", type=float, default=0.2)
    mock.add_argument("--fail-rate", type=float, default=0.0)
    mock.add_argument("--seed", type=int, default=1)
    parser.add_argument("--users", type=int, nargs="+", default=[50, 200])
    parser.add_argument("--duration", type=float, default=20)
    parser.add_argument("--warmup", type=float, default=3)
    parser.add_argument("--delay", type=float, default=0.2)
    parser.add_argument("--fail-rate", type=float, default=0.3)
    parser.add_argument("--fallback-requests", type=int, default=2000)
    parser.add_argument("--workers", type=int, default=1, help="gateway worker processes")
    parser.add_argument("--only", choices=["overhead", "fallback"])
    args = parser.parse_args()

    if args.command == "mock":
        import uvicorn

        app = mock_upstream(args.delay, args.fail_rate, args.seed)
        uvicorn.run(app, port=args.port, log_level="error", access_log=False)
        return
    if args.only != "fallback":
        overhead(args)
    if args.only != "overhead":
        fallback(args)


if __name__ == "__main__":
    main()
