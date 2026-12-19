# Verification

Run `pytest -q` for unit and gateway integration tests. These include fake-provider requests, cost calculations, upstream error handling, and checks that the SQLite usage log does not contain the test prompt or reply. Run `ruff check .` for lint.

The fake provider is a deterministic development aid, not a benchmark. No performance, savings, or production reliability claims have been measured.
