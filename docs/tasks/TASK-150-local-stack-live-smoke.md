# TASK-150 — Local Stack Live-Process Smoke Test & Process-Tree Lifecycle Teardown

- **Status:** COMPLETED & VERIFIED (Local-First Wave 3)
- **Date:** 2026-12-30
- **Owner:** Wave 3 `neon-2` (quota hit 429) — completed, tested and merged locally by Orchestrator

## Summary of Changes

1. **Live Stack Runner Lifecycle Hardening (`scripts/run_local_stack.py`, +220 lines)**
   - Added `_subprocess_creation_kwargs` (platform-safe creation flags, no new console windows on Windows).
   - Added `_normalize_proc_entries` to accept both list and tuple process descriptors.
   - Added `wait_for_stack_ready` with fast-fail on premature process exit instead of waiting out the full readiness timeout.
   - Added `_signal_process_tree`, `_terminate_children`, and `terminate_processes` for deterministic, escalating process-tree shutdown (stubborn children are killed after graceful termination).
2. **PowerShell Local Stack Entrypoint (`scripts/Start-LocalSEOStack.ps1`, new, 125 lines)**
   - Parameters `-Mode Check|Serve|Status`, `-BridgeCheck`, `-Json`, `-HostAddress 127.0.0.1`, `-RootPort 8080`, `-SearchSiloPort 8081`, `-WaterfallPort 8082`.
   - Wraps `scripts/run_local_stack.py` for zero-GCP local PC operation.
3. **Live-Process Smoke Tests (`tests/test_local_stack_live_smoke.py`, new, 551 lines, 5 tests)**
   - `test_live_search_silo_and_waterfall_v2_http_cors_preload_and_teardown`: boots real Search Silo (`uvicorn search_silo.api:app`) and Waterfall v2 Runner (`run_local_waterfall_server.py`) on ephemeral `127.0.0.1` ports with `tmp_path` storage, verifies HTTP health/CORS/preload, and tears the processes down cleanly.
   - `test_wait_for_stack_ready_fast_fails_on_premature_process_exit`.
   - `test_terminate_processes_accepts_tuple_list_and_escalates_stubborn_process`.
   - `test_start_local_seo_stack_ps1_parses_cleanly_with_ast_parser`.
   - `test_start_local_seo_stack_ps1_status_json_on_unused_ports`.

## Verification Evidence

- Command: `python -m pytest tests/test_local_stack_live_smoke.py -q` -> exit `0`, **`5 passed in 25.77s`**.
- Zero GCP / gcloud / cloud deploy / paid API calls; local PC only (loopback `127.0.0.1` ephemeral ports and `tmp_path` storage).
