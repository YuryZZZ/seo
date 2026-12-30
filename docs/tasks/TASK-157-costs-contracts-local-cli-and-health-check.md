# TASK-157 — Cross-App Local Costs & Contracts CLI Hardening, `services.yaml` Fallback & Portable `system_health_check.py`

- **Status:** COMPLETED & VERIFIED (Local-First Wave 4)
- **Date:** 2026-12-30
- **Owner:** Wave 4 `Wave4-Neon-4` (Orchestrator verified)

## Summary of Changes

1. **`scripts/validate_costs_contracts_outputs.py` (`+85/-` lines)**
   - Added `_resolve_services_yaml_path()` auto-fallback from `ROOT / "services.yaml"` to `ROOT / "archive/services.yaml"` (skipping disabled `enabled_by_default: false` entries on fallback, or cleanly emitting a `services_yaml_missing:...` warning when both are absent instead of crashing with `FileNotFoundError`).
   - Preserved and exposed `--framework-json`, `--full-scale-dir`, `--drafts-dir`, `--services-yaml`, and `--json` CLI flags with `services_yaml_path` / `services_yaml_fallback` check fields.
2. **`scripts/generate_costs_contracts_drafts.py` (`+212/-` lines)**
   - Hardened `_slug_to_output_path()` with strict `Path.resolve().is_relative_to(output_root.resolve())` containment rejecting `..`/`.` segments, backslashes, drive letters/URI schemes, double slashes, absolute paths, and control/NUL chars with `ValueError`.
   - Hardened `_render_page_markdown()` with `_yaml_scalar_str()` and `_yaml_scalar_int()` to prevent YAML frontmatter injection.
   - Added `argparse` flags (`--offline`, `--live`, `--base-url`, `--package-json`, `--output-dir`, `--json`), defaulting to offline-first (`enable_live=False`) and configurable base URL (`$SEO_SITE_BASE_URL` / `http://localhost:3000`).
3. **`scripts/build_full_scale_cost_contracts.py` (`+176/-` lines)**
   - Added `argparse` CLI flags (`--offline`, `--live`, `--base-url`, `--package-json`, `--output-dir`, `--target-keywords`, `--target-topics`, `--max-spokes-per-cluster`, `--max-repository-terms`, `--json`), defaulting to offline-first deterministic local runs.
4. **`system_health_check.py` (new/portable checkout script)**
   - Removed all hardcoded user paths (`C:\Users\yuryz\...`); derives `PROJECT_DIR = Path(__file__).resolve().parent` dynamically with `OPENCODE_CONFIG_DIR`/`OPENCODE_PROJECT_DIR` env and `--config-dir`, `--project-dir`, `--report-path`, `--json` CLI flags, quiet JSON stdout, and guaranteed SQLite handle cleanup.
5. **Regression Tests (`tests/test_costs_contracts_local_cli.py`, new)**
   - 32 offline `tmp_path`-isolated tests covering `services.yaml` archive fallback, 17 traversal/absolute slug rejections, YAML injection resistance, full 3-script offline subprocess round-trip, and `system_health_check.py --json`.

## Verification Evidence

- Orchestrator pytest: `.\venv\Scripts\python.exe -m pytest tests/test_costs_contracts_local_cli.py tests/test_validate_costs_contracts_outputs.py tests/test_generate_drafts_script.py tests/test_full_scale_builder.py -q` -> exit `0`, **`51 passed in 40.12s`**.
- Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
