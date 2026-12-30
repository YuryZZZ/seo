# TASK-141: Unified Zero-GCP Local Full-Stack Launcher & Preload Verifier (`scripts/run_local_stack.py`)

- **Status**: DONE (validated locally; zero GCP / zero paid APIs)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T09:09:00Z
- **Completed**: 2026-12-30T10:15:07Z
- **Skill**: orchestrator-loop (Neon-5 Wave 1 — Neon-4)

## Goal
Provide a single, zero-new-dependency local full-stack runner and in-process smoke verifier (`scripts/run_local_stack.py`) that launches and verifies all three platform services locally on `127.0.0.1` with isolated SQLite/local-state storage and preloaded Costs & Contracts SEO research/developments — requiring zero GCP billing, Cloud SQL, or paid third-party APIs.

## Changes Made
1. `scripts/run_local_stack.py` (new, 1103 lines):
   - Orchestrates all 3 local services on `127.0.0.1`:
     1. Root SEO/GEO Framework API (`src.api.main:app`, default `:8080`, SQLite job store)
     2. Search Silo Studio & API (`search_silo.api:app`, default `:8081`, SQLite + Costs & Contracts preset `costs-and-contracts-30591337479.europe-west2.run.app`)
     3. Waterfall Content OS v2 Runner (`waterfall-content-os/waterfall-content-os/scripts/run_local_waterfall_server.py`, default `:8082`, `LocalStateStore`)
   - Modes:
     - `--check` (default, plus `--json`): strips cloud/GCP/paid env vars (`BLOCKED_CLOUD_AND_PAID_ENV_VARS`), verifies all 3 apps in-process against isolated `TemporaryDirectory()` SQLite/local-state dirs, checks `/health`, `/ready`, `/openapi.json`, Search Silo `/` Studio HTML + `/ui/config` + `/developments` + `/content-pack`, and Waterfall `/health` + `/v2/system-readiness` + `/v2/manifest` + `/v2/studio`, then restores `os.environ`.
     - `--serve`: provisions `.local_runtime/` dirs, prints local URLs (secrets redacted/never printed), launches all 3 servers, and cleanly terminates child processes on Ctrl-C / SIGTERM.
     - `--status`: probes `http://<host>:<port>/health` for each service and reports `UP`/`DOWN`.
2. `tests/test_local_stack_launcher.py` (new, 9 tests):
   - Covers CLI arg parsing, env-var defaults, port/mode validation, cloud/paid env stripping, secret redaction, in-process `--check` across all 3 apps, and `--status` against unreachable and live local servers.

## Verification (Observed)
- `python scripts/run_local_stack.py --check --json` → exit `0`, `"all_ok": true`, `"zero_gcp": true`:
  - `root_seo_api`: `/health` 200 (`healthy`), `/ready` 200, `/openapi.json` 200 (`202` routes), SQLite job store.
  - `search_silo_studio`: `/health` 200, `/` Studio HTML 200 (`59881` bytes, `has_preset_preload: true`), `/ui/config` 200 (`SEO-GEO-2027`, `zero_gcp_project: true`), `/developments` 200 (`Costs & Contracts`, `8` roadmap steps, `11` documented artifacts), `/content-pack` 200 (`has_developments: true`).
  - `waterfall_v2_runner`: `/health` 200 (`runtime_mode: local`, `LocalStateStore`, `60` active fields), `/v2/system-readiness` 200 (`PRODUCTION_READY`, `wiring_audit_passed: true`, `36` endpoints, `60` active columns), `/v2/manifest` 200 (`7` stages), `/v2/studio` 200 (`64423` bytes).
- `python -m pytest tests/test_local_stack_launcher.py -v` → **9 passed in 111.02s (0:01:51)** (`EXIT=0`).
- Verified `.local_runtime` does not exist after checks (`NO_LOCAL_RUNTIME`).

## Done Criteria
- [x] Zero new dependencies, zero GCP/paid API calls, zero secret printing.
- [x] `--check --json`, `--serve`, and `--status` implemented and tested.
- [x] All 3 services pass `--check --json` with `all_ok: true` and `zero_gcp: true`.
- [x] All 9 tests in `tests/test_local_stack_launcher.py` pass.
- [x] Scoped files committed locally on `master` (no push).
