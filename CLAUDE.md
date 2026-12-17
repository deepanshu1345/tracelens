# CLAUDE.md

Standing instructions for this repo. The other assistant has `AGENTS.md`;
both point at `collab/PROTOCOL.md`.

## My lane

`src/tracelens/{masking,costing,limits,providers,config,db}`, `tests/unit`,
`pyproject.toml`, `docker-compose.yml`, `.github/`, `collab/CONTRACTS.md`,
`config/prices.yaml`, `config/routes.yaml`.

Not mine: `src/tracelens/{api,tracing}`, `scripts/`, `docs/`, `README.md`,
`tests/integration`, `tests/e2e`, the dashboard template. Requests for those
go in `collab/inbox-codex.md`.

## Build rules

- PII masking and unmasking is pure, deterministic, and never calls a
  network or a provider. Tested with labelled samples before it is ever
  wired to a real request.
- Verhoeff (Aadhaar) and Luhn (card) are implemented once, tested against
  known-valid and known-invalid numbers, not just happy-path samples.
- Cost calculation reads `config/prices.yaml`; a price is never hardcoded
  in Python.
- No agent names anywhere in the repository. See `AGENTS.md`.
