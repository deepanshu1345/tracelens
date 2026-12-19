# Architecture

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

Every provider has the same small interface: a `name` and `complete(payload) -> response`, both in the OpenAI chat-completions format. Masking and fallback are wrappers with that same interface, so the API does not know they are there.

**Masking is outside fallback.** The message is masked once, before any provider is chosen, so a fallback provider can never receive the original text. If masking fails, nothing is sent.

**The placeholder map lives in memory for one request.** Placeholders are numbered across the whole conversation, so two messages never share one. Only counts per type are logged.

**Checksums gate the long numbers.** A 16-digit number is masked as a card only if it passes the Luhn check, and a 12-digit number as Aadhaar only if it passes Verhoeff. This keeps order numbers and IDs intact.

**Cost follows the model that answered.** After a fallback, the call is logged and priced under the fallback's model, not the one requested.

Provider errors return a generic 502 and are logged. Upstream error text is never included, because providers can echo prompt content in it.
