# TASK-208 — Unified Local Operator Docs & `Start-LocalSEOStack.ps1` `-Mode Doctor` / `-Mode Bridge`

- **Status:** DONE (local PC only, verified green by orchestrator 2026-12-30T15:57Z)
- **Owner:** `neon-5` (verified & committed by orchestrator)
- **Scope:** Local PC only — zero GCP / `gcloud` / cloud deploy / paid API calls.

## Summary of Changes
- `scripts/Start-LocalSEOStack.ps1`: added `-Mode Doctor` (delegating to `scripts/local_doctor.py` with `--host`, `--ports`, `--json`) and `-Mode Bridge` (delegating to `scripts/run_local_stack.py --check --bridge-check`).
- `README.md`, `waterfall-content-os/waterfall-content-os/docs/LOCAL_PC_QUICKSTART.md`, `search-silo/README.md`: documented the unified zero-GCP local PC operator runbook (`Doctor`/`Check`/`Bridge`/`Serve`/`Status`, `local_doctor.py`, `run_local_stack.py`, `local_bridge_e2e.py`, `/v2/site-discovery`, `/v2/local-graphs`).
- `tests/test_operator_docs_and_ps1_modes.py` (new, 6 tests: PS1 AST parse, `-Mode Doctor -Json` exit `0`, doc coverage & portable links).

## Observed Verification (Local PC Only)
- `python -m pytest tests/test_operator_docs_and_ps1_modes.py tests/test_docs_links_and_pytest_config.py -q` -> **EXIT 0**: `10 passed`.
- Worker also verified `Start-LocalSEOStack.ps1 -Mode Doctor -Json` and `-Mode Bridge -Json` -> both **EXIT 0** (`ok=true`, `zero_gcp=true`).

Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
