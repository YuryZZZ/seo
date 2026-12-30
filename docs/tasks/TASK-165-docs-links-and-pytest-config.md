# TASK-165 — Docs Link Portability, Stale Path Cleanup & Pytest Config Deduplication

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:06Z)
- **Owner:** `neon-2` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `docs/CURRENT_STATUS.md`: fixed stale `waterfall-content-os/waterfall-content-os/contracts/L5.json` -> `waterfall-contracts/contracts/L5.json` and converted 113 machine-specific `file:///c:/...` / `file:///d:/...` links in older task index lines to portable relative `./tasks/...` links.
- `docs/tasks/TASK-146-live-bridge-verification.md`: added companion cross-link to `./TASK-146-cross-app-local-e2e-bridge.md`.
- `pyproject.toml`: removed shadowed `[tool.pytest.ini_options]` table so `pytest.ini` is the single source of truth (eliminates `WARNING: ignoring pytest config in pyproject.toml!`).
- `tests/test_docs_links_and_pytest_config.py` (new, 4 tests).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_docs_links_and_pytest_config.py -q` -> **EXIT 0**: `4 passed` (`configfile: pytest.ini`, zero config-shadowing warning).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
