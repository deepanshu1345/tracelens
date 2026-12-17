# AGENTS.md

The other assistant's standing instructions for this repo. Codex has its own
lane below; both point at `collab/PROTOCOL.md`.

## Codex's lane

`src/tracelens/{api,tracing}`, `scripts/`, `docs/`, `README.md`,
`tests/integration`, `tests/e2e`, the dashboard template.

Not Codex's: `src/tracelens/{masking,costing,limits,providers,config,db}`,
`tests/unit`, `pyproject.toml`, `docker-compose.yml`, `.github/`,
`config/prices.yaml`, `config/routes.yaml`. Requests for those go in
`collab/inbox-claude.md`.

## Build rules

- Every number in `docs/results.md` comes from actually running Locust or
  pytest against the real stack (Postgres, Redis, a mock upstream), named,
  with the command that produced it.
- A format-translation claim is backed by a round-trip test against a
  recorded sample payload, not an assumption about a provider's shape.
- No agent names anywhere in the repository. See `CLAUDE.md`.
