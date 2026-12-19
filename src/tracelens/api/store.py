"""Store request metadata locally without retaining prompts or responses."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path


class CallStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS call_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                model TEXT NOT NULL, provider TEXT NOT NULL,
                prompt_tokens INTEGER, completion_tokens INTEGER,
                cost_usd REAL, latency_ms REAL NOT NULL, status TEXT NOT NULL
            )""")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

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
    ) -> None:
        with self._lock, self._connect() as db:
            db.execute(
                """INSERT INTO call_logs
                (model, provider, prompt_tokens, completion_tokens, cost_usd, latency_ms, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (model, provider, prompt_tokens, completion_tokens, cost_usd, latency_ms, status),
            )

    def usage(self) -> list[dict]:
        with self._lock, self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("""SELECT model, provider, count(*) AS calls,
                sum(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS errors,
                sum(prompt_tokens) AS prompt_tokens, sum(completion_tokens) AS completion_tokens,
                sum(cost_usd) AS cost_usd, count(cost_usd) AS priced_calls,
                avg(latency_ms) AS mean_latency_ms
                FROM call_logs GROUP BY model, provider ORDER BY model, provider""").fetchall()
            return [dict(row) for row in rows]
