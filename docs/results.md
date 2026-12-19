# Verification

Run `pytest -q` for unit and gateway integration tests. These include fake-provider requests, cost calculations, masking, retry and fallback, upstream error handling, a full run of `scripts/demo.py`, and checks that the SQLite usage log does not contain the test prompt or reply. Run `ruff check .` for lint.

The fake provider is a deterministic development aid, not a benchmark. No performance, savings, or production reliability claims have been measured.
