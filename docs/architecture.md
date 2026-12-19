# Architecture

A client sends a text chat-completion request to the FastAPI gateway. The gateway calls either the fake provider or the configured OpenAI-compatible HTTP provider, returns the response, and records usage metadata in SQLite. The local dashboard reads aggregated data from `/usage`.

```mermaid
flowchart LR
    Client --> Gateway[FastAPI gateway]
    Gateway --> Provider[Fake or OpenAI-compatible provider]
    Gateway --> SQLite[(SQLite usage metadata)]
    Dashboard --> Gateway
```

Provider errors return a generic 502, with an error recorded for the call. Costs are estimated only for models with configured rates and valid token counts. The default fake provider works offline; a real provider receives the request content. This local v1 does not provide authentication, masking, streaming, budgets or fallback.
