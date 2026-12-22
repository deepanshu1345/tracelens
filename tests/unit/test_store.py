"""The call store, as several worker processes would share it."""

from __future__ import annotations

import sqlite3
import threading

from tracelens.api.store import CallStore


def _record(store: CallStore, model: str) -> None:
    store.record(
        model=model,
        provider="openai",
        prompt_tokens=10,
        completion_tokens=2,
        cost_usd=0.001,
        latency_ms=12.5,
        status="ok",
        fallback_count=0,
        pii_masked={"EMAIL": 1},
    )


def test_two_stores_on_one_file_see_each_others_calls(tmp_path):
    first, second = CallStore(tmp_path / "calls.sqlite3"), CallStore(tmp_path / "calls.sqlite3")
    _record(first, "gpt-4o-mini")
    _record(second, "gpt-4o-mini")

    (row,) = first.usage()
    assert (row["model"], row["calls"]) == ("gpt-4o-mini", 2)
    assert second.pii_masked() == {"EMAIL": 2}
    first.close()
    second.close()


def test_the_file_uses_write_ahead_logging(tmp_path):
    store = CallStore(tmp_path / "calls.sqlite3")
    (mode,) = store._db.execute("PRAGMA journal_mode").fetchone()
    assert mode == "wal"
    store.close()


def test_opens_a_file_another_worker_is_writing_to(tmp_path):
    # Gateway workers start together and race to switch a new file to WAL.
    # SQLite answers the loser "database is locked" at once instead of
    # waiting, so the store must wait for the writer itself.
    path = tmp_path / "calls.sqlite3"
    writer = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    writer.execute("CREATE TABLE IF NOT EXISTS other (x)")
    writer.execute("BEGIN IMMEDIATE")
    threading.Timer(0.3, writer.execute, ["COMMIT"]).start()

    store = CallStore(path)
    _record(store, "gpt-4o-mini")
    assert store.usage()[0]["calls"] == 1
    store.close()
    writer.close()
