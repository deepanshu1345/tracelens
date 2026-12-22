# Results

Measured on 2026-12-23 on one machine: Apple M1, 8 cores, 8 GB, macOS 27.3,
Python 3.14.0, httpx 0.29.0, uvicorn 0.58.0. The load client, the gateway and
the mock upstream all ran on that machine and shared its CPUs.

No real provider was called. Every number here comes from local stand-ins,
so it says nothing about a real model's speed, cost or answers.

## PII detection

```sh
uv run python scripts/make_pii_samples.py   # writes eval/pii_samples.jsonl
uv run python scripts/eval_pii.py
```

`eval/pii_samples.jsonl` has 200 synthetic support messages holding 200
labelled values. 70 messages hold only things that look like personal data
and are not, and about a third of the others have one of those mixed in:
invoice numbers that look like mobiles, 12-digit ticket numbers, order numbers
of card length, version strings shaped like IP addresses. Labels come from how
each message was built, not from running the detectors. A detection counts as
correct only if its type and its exact text both match a label.

| Type | Labelled | Found correctly | False alarms | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| Email | 33 | 33 | 0 | 1.00 | 1.00 |
| Indian mobile | 41 | 40 | 11 | 0.78 | 0.98 |
| PAN | 34 | 29 | 0 | 1.00 | 0.85 |
| Aadhaar | 37 | 37 | 1 | 0.97 | 1.00 |
| Card | 27 | 27 | 3 | 0.90 | 1.00 |
| IPv4 | 28 | 28 | 3 | 0.90 | 1.00 |
| **All** | **200** | **194** | **18** | **0.92** | **0.97** |

The first run of this evaluation scored 0.70 precision and 0.81 recall
overall, and found two bugs:

- The mobile pattern had no boundary at its start, so it read the last ten
  digits of a 12-digit ticket number as a phone number. It also missed the
  common `98765 43210` grouping and a leading `0`.
- The card pattern took the space after the number into the match, so the
  provider saw `<CARD_1>was charged`.

Both are fixed, with tests that fail on the old patterns
(`tests/unit/test_detectors.py`, `tests/unit/test_mask.py`). Mobile went from
0.38 precision and 0.63 recall to 0.78 and 0.98; card went from 0.27 and 0.30
to 0.90 and 1.00. The other types did not change.

What it still gets wrong, and why it was left alone:

- **Invoice numbers read as mobiles** (all 11 mobile false alarms). A
  10-digit number starting with 6 to 9 is a valid Indian mobile; telling them
  apart needs the words around it, which a pattern does not use.
- **Lowercase PAN** (all 5 PAN misses). The pattern is case-sensitive on
  purpose, because lowercase five-letters-four-digits-one-letter strings are
  common in ids and file names.
- **Order numbers that pass the card checksum.** A random 16-digit number
  passes the Luhn check one time in ten, so some order numbers are masked as
  cards (2 of the 3 card false alarms).
- **Version strings that are valid IP addresses** (all 3 IPv4 false alarms).
- **One mobile read as Aadhaar.** `+919594941410` without its `+` happens to
  be a valid Aadhaar number, and Aadhaar wins when the two overlap.

Read these numbers with two cautions. The same person wrote the samples and
fixed the detectors, so the results after the fix are optimistic. And
precision depends on how many look-alikes the set contains; real traffic will
have a different mix.

## Added latency

```sh
uv run python scripts/load_test.py --only overhead              # one worker process
uv run python scripts/load_test.py --only overhead --workers 4  # four
```

A mock upstream answers every request after exactly 200 ms. Each user sends a
request, waits for the answer and sends the next, for 20 seconds after a
3-second warm-up. The same load runs once straight at the mock and once
through the gateway; the added latency is the difference.

One gateway process, as `uvicorn tracelens.api.run:app` starts it:

| Users | Path | Requests/s | p50 ms | p95 ms | p99 ms | Errors |
|---:|---|---:|---:|---:|---:|---:|
| 50 | direct | 246 | 202.8 | 205.7 | 206.9 | 0 |
| 50 | gateway | 241 | 203.5 | 216.0 | 304.8 | 0 |
| 200 | direct | 983 | 202.9 | 206.6 | 208.2 | 0 |
| 200 | gateway | 190 | 1059.8 | 1099.9 | 1130.1 | 0 |

Four gateway processes (`--workers 4`):

| Users | Path | Requests/s | p50 ms | p95 ms | p99 ms | Errors |
|---:|---|---:|---:|---:|---:|---:|
| 50 | direct | 245 | 203.0 | 207.0 | 220.7 | 0 |
| 50 | gateway | 241 | 204.8 | 216.3 | 234.9 | 0 |
| 200 | direct | 980 | 203.0 | 206.6 | 207.8 | 0 |
| 200 | gateway | 665 | 206.3 | 590.4 | 617.6 | 0 |

| Users | Workers | Added at p50 | Added at p95 |
|---:|---:|---:|---:|
| 50 | 1 | 0.7 ms | 10.3 ms |
| 200 | 1 | 857 ms | 893 ms |
| 50 | 4 | 1.8 ms | 9.3 ms |
| 200 | 4 | 3.3 ms | 384 ms |

At 50 users the gateway adds about a millisecond at the median. At 200 users
one process tops out near 190 requests a second, so requests queue; four
processes serve 665 a second with the median nearly untouched, though one
request in twenty waits about 0.4 s longer. The long tail suggests the four
processes did not get equal shares of the connections; that was not looked
into. Set `TRACELENS_WORKERS` for docker compose, or `--workers` for uvicorn.

The 200 ms mock is a harsh case. A real model takes seconds to answer, so the
same 200 users would send far fewer requests a second and the per-request
cost would matter less.

### What changed to get here

The first valid run, before any changes, measured this with one process:

| Users | Requests/s | p50 ms | p95 ms | Added at p50 | Added at p95 |
|---:|---:|---:|---:|---:|---:|
| 50 | 193 | 255.1 | 321.2 | 52 ms | 116 ms |
| 200 | 154 | 1232.1 | 1699.1 | 1029 ms | 1493 ms |

Removing one suspect at a time showed where the 52 ms went:

- **Reconnecting to the upstream** was most of it. httpx keeps 20 idle
  connections by default, so with 50 requests in flight, 30 opened a new
  connection every time. The provider now keeps 50
  (`providers/openai.py`). Keeping 100 or more made 200 users slower: one
  httpx pool slowed sharply as it held more idle connections.
- **The SQLite log write** cost a few milliseconds: it opened a connection
  and committed on every request, blocking the server meanwhile. The store
  now keeps one connection in WAL mode (`api/store.py`). Measuring four
  workers then caught a startup race in that change, where workers opening a
  new file together crashed; it is fixed and tested
  (`tests/unit/test_store.py`).

The spec asked for Locust. The script uses its own client instead, one
keep-alive socket per user, after the first client tried, httpx, could not
drive 200 users: on this machine it managed 87 requests a second against a
mock that serves 981.

## Fallback

```sh
uv run python scripts/load_test.py --only fallback
```

2000 requests from 50 users, with each mock upstream failing 30% of calls at
random with a 500. The gateway tries each provider twice.

| Setup | Succeeded | Failed | Success rate | Expected | Answered by the backup |
|---|---:|---:|---:|---:|---:|
| One provider | 1833 | 167 | 91.6% | 91.0% | 0 |
| With a backup also failing 30% | 1989 | 11 | 99.5% | 99.2% | 177 |

The expected rates assume independent failures: a request fails only if every
attempt fails, so 1 - 0.3² with one provider and 1 - 0.3⁴ with two.

## Not measured

- **Budgets under concurrent requests.** Budgets are not part of this
  version.
- **A real provider.** No API key was used, so speed, cost and answer quality
  with a real model are unknown.
- **Streaming.** Not supported in this version.

## Tests

`uv run pytest -q` runs 125 tests without network access or API keys: masking
and its checksums, the detector bugs above, cost calculation, retry and
fallback, upstream error handling, the store, the gateway end to end, a full
run of `scripts/demo.py`, and a check that the SQLite log never holds the test
prompt or reply. `uv run ruff check .` lints.
