# TraceLens

TraceLens is a small local gateway for non-streaming chat completions. It forwards requests to a fake provider or one OpenAI-compatible upstream, records usage metadata in SQLite, and displays totals by model. The fake provider is the default, so the demo needs no API key.

## Run locally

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
  -d '{"model":"demo","messages":[{"role":"user","content":"Hello TraceLens"}]}'
```

The fake provider echoes the message and uses approximate whitespace-based token counts. Refresh the dashboard to see the call. `GET /health` shows the selected provider and `GET /usage` returns aggregated usage as JSON. The database defaults to `tracelens.sqlite3` in the working directory; set `TRACELENS_DB_PATH` to change it.

## Use an upstream

Set the variables before starting the server:

```sh
export TRACELENS_PROVIDER=openai
export OPENAI_API_KEY='your-key'
# Optional: export OPENAI_BASE_URL='https://your-compatible-server.example/v1'
uvicorn tracelens.api.run:app --host 127.0.0.1 --port 8000
```

Choose a model supported by your upstream in the request. Requests, including message content, are sent to that upstream. Only text-message, non-streaming chat requests are supported; this is not a full OpenAI API implementation.

## Optional cost estimates

Costs are unpriced unless you supply a YAML file via `TRACELENS_PRICES_FILE`. Rates are USD per million tokens; the values below are illustrative, not actual provider prices:

```yaml
example-model:
  input_per_million: 1.0
  output_per_million: 2.0
```

Use the requested model name as the key and maintain the rates yourself. The dashboard indicates how many calls were priced. Estimates depend on the upstream's token counts and exclude charges not represented by these rates.

## Boundaries

The gateway logs model, provider, token counts, estimated cost, latency, status and timestamp; it does not intentionally store prompt or response bodies in its SQLite usage log. It has no authentication, so bind it to localhost. PII masking, streaming, budgets, fallback, multiple upstream routing and production deployment are outside this v1. Other modules in the repository are experiments and are not wired into the gateway.

Run the tests with `pytest -q` and lint with `ruff check .`.
