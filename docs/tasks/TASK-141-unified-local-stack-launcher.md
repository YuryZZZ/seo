# TASK-141: Unified Local Full-Stack Launcher & Preload Integrator (`scripts/run_local_stack.py`)

- **Status**: DONE (validated locally; zero GCP billing / paid API dependencies)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T09:09:00Z
- **Completed**: 2026-12-30T10:15:09Z
- **Skill**: orchestrator-loop (Neon-5 local orchestrator — Wave 1, Neon-4)

## Goal
Provide a single zero-new-dependency local full-stack runner and self-check verifier so all three SEO/GEO apps — Root SEO/GEO Framework (`:8080`), Search Silo Studio & API with preloaded Costs & Contracts data (`:8081`), and Waterfall Content OS v2 Runner (`:8082`) — can be verified and launched on this PC with zero GCP billing or paid API usage.

## Implementation
1. **`scripts/run_local_stack.py` (new, 1,103 lines):**
   - `--check` (default, plus `--json`): runs in-process ASGI/dispatcher health and readiness checks across all 3 services in isolated temporary local SQLite / `LocalStateStore` directories, stripping all cloud/GCP/paid API environment variables (`BLOCKED_CLOUD_AND_PAID_ENV_VARS`) and restoring `os.environ` afterward.
     - **Root SEO/GEO Framework (`src.api.main:app`)**: verifies `/health` (200), `/ready` (200), `/openapi.json` (200, 202 routes), SQLite job store.
     - **Search Silo Studio & API (`search_silo.api:app`)**: verifies `/health` (200), `/` Studio HTML with Costs & Contracts preset (`costs-and-contracts-30591337479.europe-west2.run.app`), `/ui/config` (zero GCP project), `/silo/site/{domain}/developments` (8 roadmap steps, 11 documented artifacts), and `/silo/site/{domain}/content-pack` (`has_developments: true`).
     - **Waterfall Content OS v2 Runner (`run_local_waterfall_server.py`)**: verifies `/health` (`runtime_mode: local`, `LocalStateStore`, `active_fields: 60`), `/v2/system-readiness` (`PRODUCTION_READY`, `wiring_audit_passed: true`, 36 endpoints, 60 active columns), `/v2/manifest` (7 stages), and `/v2/studio` HTML (64,423 bytes).
   - `--serve`: creates `.local_runtime/` storage subdirectories, prints local URLs (never printing tokens/secrets), launches all 3 servers on `127.0.0.1` (`8080`, `8081`, `8082`), and cleanly terminates child processes on Ctrl-C.
   - `--status`: probes `http://<host>:<port>/health` for each service with short timeout and reports UP/DOWN cleanly.
2. **`tests/test_local_stack_launcher.py` (new, 9 tests):**
   - Covers CLI flag parsing, env var defaults, invalid/duplicate port & conflicting mode rejection, cloud/paid env stripping, service spec & secret redaction, end-to-end `--check` across all 3 apps with zero GCP, and `--status` against both unreachable and live localhost HTTP servers.

## Verification (Observed)
- **`python scripts/run_local_stack.py --check --json`:** exit `0`, `all_ok: true`, `zero_gcp: true` across all 3 services (`root_seo_api`: 202 routes, `search_silo_studio`: Costs & Contracts 8 roadmap steps / 11 documented artifacts, `waterfall_v2_runner`: `PRODUCTION_READY`, 60 active columns, 36 endpoints).
- **`python -m pytest tests/test_local_stack_launcher.py -v`:** `9 passed in 111.02s (0:01:51)`, exit `0`.
- **Workspace hygiene:** confirmed no `.local_runtime/` directory or scratch files left behind.
