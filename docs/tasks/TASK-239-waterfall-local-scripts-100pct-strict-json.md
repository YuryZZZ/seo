# TASK-239 — Waterfall Local Scripts `allow_nan=False` Final Sweep -> Absolute 100% Across All 13 Scripts

- **Wave**: 21 (`neon-5`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `waterfall-content-os/waterfall-content-os/scripts/local_cms_exporter.py`
  - `waterfall-content-os/waterfall-content-os/scripts/local_state_store.py`
  - `waterfall-content-os/waterfall-content-os/scripts/local_studio_ui.py`
  - `waterfall-content-os/waterfall-content-os/scripts/run_local_all_graphs_smoke.py`
  - `waterfall-content-os/waterfall-content-os/scripts/run_local_council_graph.py`
  - `waterfall-content-os/waterfall-content-os/scripts/run_local_langflow_article_graph.py`
  - `waterfall-content-os/waterfall-content-os/scripts/run_local_waterfall_server.py`
  - `tests/test_waterfall_local_strict_json_gate.py`

## Summary
- Added `allow_nan=False` to all 21 remaining `json.dumps` calls across the 7 local Waterfall scripts.
- Dropped `LEGACY_WATERFALL_NON_STRICT_JSON_CAPS` in `tests/test_waterfall_local_strict_json_gate.py` so the gate enforces **100% `allow_nan=False` across all 13 git-tracked local Waterfall scripts (`43/43` calls, zero exclusions)**.

## Verification Evidence
- `python -m pytest tests/test_waterfall_local_strict_json_gate.py waterfall-content-os/waterfall-content-os/tests/test_waterfall_local_scripts_hardening.py waterfall-content-os/waterfall-content-os/tests/test_local_studio_ui.py waterfall-content-os/waterfall-content-os/tests/test_local_waterfall_server.py -q`
  - Exit `0`: **`62 passed in 6.60s`** (`0 failed`, `0 skipped`, `0 warnings`).
