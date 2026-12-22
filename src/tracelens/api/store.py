"""Store request metadata locally without retaining prompts or responses."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path


def _switch_to_wal(db: sqlite3.Connection, wait_seconds: float = 10.0) -> None:
    """Workers that start together race to switch a new file to WAL. SQLite
    tells the losers "database is locked" at once rather than waiting out the
    busy timeout, so wait here instead."""
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            db.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or time.monotonic() > deadline:
                raise
            time.sleep(0.02)


class CallStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        # One connection for the life of the store: opening one per request
        # cost a few milliseconds each under load (docs/results.md). WAL lets
        # several worker processes share the file. NORMAL sync can lose the
        # last writes on a power cut, not when the app crashes, which is
        # acceptable for a usage log.
        self._db = sqlite3.connect(path, timeout=10, check_same_thread=False)
        _switch_to_wal(self._db)
        self._db.execute("PRAGMA synchronous=NORMAL")
        with self._lock, self._db as db:
            db.execute("""CREATE TABLE IF NOT EXISTS call_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                model TEXT NOT NULL, provider TEXT NOT NULL,
                prompt_tokens INTEGER, completion_tokens INTEGER,
                cost_usd REAL, latency_ms REAL NOT NULL, status TEXT NOT NULL,
                fallback_count INTEGER NOT NULL, pii_masked TEXT NOT NULL
            )""")

    def close(self) -> None:
        self._db.close()

    def record(
        self,
        *,
        model: str,
        provider: str,
        prompt_tokens: int | None,
        completion_tokens: int | None,
        cost_usd: float | None,
        latency_ms: float,
        status: str,
        fallback_count: int,
        pii_masked: dict[str, int],
    ) -> None:
        with self._lock, self._db as db:
            db.execute(
                """INSERT INTO call_logs
                (model, provider, prompt_tokens, completion_tokens, cost_usd, latency_ms, status,
                 fallback_count, pii_masked)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    model,
                    provider,
                    prompt_tokens,
                    completion_tokens,
                    cost_usd,
                    latency_ms,
                    status,
                    fallback_count,
                    json.dumps(pii_masked),
                ),
            )

    def usage(self) -> list[dict]:
        with self._lock, self._db as db:
            cursor = db.cursor()
            cursor.row_factory = sqlite3.Row
            rows = cursor.execute("""SELECT model, provider, count(*) AS calls,
                sum(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS errors,
                sum(fallback_count > 0) AS fallbacks,
                sum(prompt_tokens) AS prompt_tokens, sum(completion_tokens) AS completion_tokens,
                sum(cost_usd) AS cost_usd, count(cost_usd) AS priced_calls,
                avg(latency_ms) AS mean_latency_ms
                FROM call_logs GROUP BY model, provider ORDER BY model, provider""").fetchall()
            return [dict(row) for row in rows]

    def pii_masked(self) -> dict[str, int]:
        with self._lock, self._db as db:
            return dict(
                db.execute("""SELECT item.key, sum(item.value)
                FROM call_logs, json_each(call_logs.pii_masked) AS item
                GROUP BY item.key ORDER BY item.key""").fetchall()
            )
