# TASK-151 — Root SEO Local Costs & Contracts Preload/Blueprint API & UTC Timestamp Cleanup

- **Status:** COMPLETED & VERIFIED (Local-First Wave 3)
- **Date:** 2026-12-30
- **Owner:** Wave 3 `neon-3` (completed by Orchestrator during quota idle)
- **Note:** Code/test docstrings historically label this work `TASK-149`; functional mapping is `TASK-151`.

## Summary of Changes

1. **Offline Local Preload Router (`src/api/routes/local_preload.py`, new, 461 lines)**
   - `GET /api/v1/local/preload/costs-contracts` — returns the local Costs & Contracts summary artifact plus preloaded roadmap/artifact metadata (no network/GCP).
   - `POST /api/v1/local/preload/costs-contracts/blueprint` — builds a deterministic site blueprint from supplied domain/location/keywords (`CostsContractsBlueprintRequest`, `build_costs_contracts_preload`, `build_costs_contracts_blueprint`, `_build_internal_links`, `_humanize_identifier`, `_normalize_domain`, `_normalize_location`, `_load_summary_artifact`).
   - Mounted in `src/api/routes/__init__.py` (`+3` lines: `local_preload_router` import, `__all__`, `include_routers`).
2. **Costs & Contracts Writer Hardening (`src/full_scale_cost_contracts.py`, 188 lines changed)**
   - `_resolve_output_dir` / `_resolve_contained_path` with `is_relative_to(resolved_base)` containment check.
   - `_write_json(path, payload, base_dir=None)` deterministic JSON output with explicit UTF-8 encoding (`read_text`/`write_text(encoding="utf-8")`).
   - `_normalize_keyword(term | None)` safe keyword normalization.
3. **UTC-Aware Timestamps**
   - `src/api/exceptions.py`: replaced deprecated naive UTC with `datetime.now(timezone.utc).isoformat()` for the error `"timestamp"`.
   - `src/analytics/reporter.py`: `"merged_at"` and `"checked_at"` now use `datetime.now(timezone.utc).isoformat()`.
4. **Tests**
   - `tests/test_local_preload_and_utc_cleanup.py` (new, 334 lines, 11 test functions / 16 collected with parametrization).
   - `tests/test_utc_and_costs_contracts_preload.py` (new, 418 lines, 7 tests).

## Verification Evidence

- Command: `python -m pytest tests/test_local_preload_and_utc_cleanup.py tests/test_utc_and_costs_contracts_preload.py -q` -> exit `0`, **`23 passed in 15.30s`** (`16` + `7`).
- Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
