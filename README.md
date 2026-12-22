# TraceLens

TraceLens is a small local gateway that sits between an app and its LLM provider. Apps call it as if it were the OpenAI chat-completions API, and it:

- masks emails, Indian mobile numbers, PAN, Aadhaar, card numbers and IPv4 addresses before a message leaves, then puts the real values back in the reply
- retries a failed call once, then falls back to a second provider
- logs tokens, estimated cost, latency and masked-data counts to SQLite, never the prompts or replies
- shows the totals on a usage page

![Usage page after running the demo](docs/dashboard.png)

## Demo

No API key is needed. With [uv](https://docs.astral.sh/uv/) installed:

```sh
uv sync --extra dev
uv run python scripts/demo.py
```

It starts the gateway and two local stand-in providers, sends four requests over HTTP, and prints what each side saw:

```text
== 3. The primary is down: one retry, then the backup answers
  app sent:       Summarise the ticket from asha@example.com
  primary saw:    Summarise the ticket from <EMAIL_1>  [503]
  primary saw:    Summarise the ticket from <EMAIL_1>  [503]
  backup saw:     Summarise the ticket from <EMAIL_1>  [200]
  app got back:   Fake reply to: Summarise the ticket from asha@example.com
```

Then open http://127.0.0.1:8000 for the usage page. The stand-ins only echo their input; they are not models.

## How it works

```mermaid
flowchart LR
    Client --> Gateway[FastAPI gateway]
    Gateway --> Mask[Mask messages]
    Mask --> Fallback[Retry and fallback]
    Fallback --> Primary[Primary provider]
    Fallback -.-> Backup[Fallback provider]
    Gateway --> SQLite[(SQLite usage log)]
    Dashboard --> Gateway
```

Masking and fallback wrap the provider behind the same interface, so the API does not know they are there. More in [docs/architecture.md](docs/architecture.md).

## Results

Measured locally against stand-in providers. The method, full tables and commands are in [docs/results.md](docs/results.md).

- **PII detection** on 200 labelled synthetic messages: 0.92 precision and 0.97 recall overall. The first run found two detector bugs; it scored 0.70 and 0.81 before they were fixed.
- **Added latency** with a mock upstream that answers in 200 ms: about 1 ms at the median with 50 users. One process tops out near 190 requests a second; four processes served 665 a second to 200 users.
- **Fallback** with every upstream failing 30% of calls: 91.6% of requests succeeded with one provider and 99.5% with a backup.

## Run locally

### With Docker

```sh
cp .env.example .env   # optional; the fake provider needs no settings
docker compose up --build
```

The gateway listens on http://127.0.0.1:8000 and keeps its log in a Docker volume. Set `TRACELENS_WORKERS` in `.env` for more worker processes.

### Without Docker

Python 3.12 or newer is required.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
uvicorn tracelens.api.run:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 for the usage view. In another terminal, send a demo request:

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"demo","messages":[{"role":"user","content":"Hello from asha@example.com"}]}'
```

The reply has the usual OpenAI fields plus a `tracelens` object with the provider and model that answered, the fallback count, and how many values of each type were masked.

The fake provider echoes the message and uses approximate whitespace-based token counts. Refresh the dashboard to see the call. `GET /health` shows the selected provider and `GET /usage` returns aggregated usage as JSON. The database defaults to `tracelens.sqlite3` in the working directory; set `TRACELENS_DB_PATH` to change it.

## Use an upstream

Set the variables before starting the server:

```sh
export TRACELENS_PROVIDER=openai
export OPENAI_API_KEY='your-key'
# Optional: export OPENAI_BASE_URL='https://your-compatible-server.example/v1'
uvicorn tracelens.api.run:app --host 127.0.0.1 --port 8000
```

Choose a model supported by your upstream in the request. Message contents are masked before they are sent to that upstream. Only text-message, non-streaming chat requests are supported; this is not a full OpenAI API implementation.

To add a fallback, point it at any OpenAI-compatible server:

```sh
export TRACELENS_FALLBACK_BASE_URL='https://your-backup.example/v1'
export TRACELENS_FALLBACK_API_KEY='backup-key'      # omit if the server needs none
export TRACELENS_FALLBACK_MODEL='backup-model-name' # omit to keep the requested model
```

A timeout, connection failure, 429 or 5xx is retried once and then passed to the fallback. Other 4xx errors are returned at once, because another provider would not fix a bad request.

## Optional cost estimates

Costs are unpriced unless you supply a YAML file via `TRACELENS_PRICES_FILE`. `config/prices.yaml` has rates copied from provider pricing pages on the date noted in the file. Rates are USD per million tokens:

```yaml
example-model:
  input_per_million: 1.0
  output_per_million: 2.0
```

Use the name of the model that answers as the key and maintain the rates yourself. The dashboard indicates how many calls were priced. Estimates depend on the upstream's token counts and exclude charges not represented by these rates.

## Boundaries

- Masking covers message text only. Other request fields are forwarded unchanged.
- Detection uses patterns plus checksums for card and Aadhaar numbers. Names, addresses and other formats are not detected, and some look-alikes, such as invoice numbers shaped like phone numbers, are masked by mistake. See the PII section of [docs/results.md](docs/results.md).
- There is no authentication, so bind the gateway to localhost.
- Streaming, per-team keys, budgets and rate limits are not included.
- `providers/anthropic.py` translates request and response formats but is not connected to the gateway.

## What I would do next

- Use the words around a number, so an invoice number is not masked as a phone number.
- Connect the Anthropic translator, so the fallback can be a different provider's API.
- Stream replies. Unmasking across chunks is written and tested (`masking/stream.py`) but not wired in.
- Per-team keys and budgets, which need state shared between workers, such as Redis.

Run the tests with `pytest -q` and lint with `ruff check .`.
