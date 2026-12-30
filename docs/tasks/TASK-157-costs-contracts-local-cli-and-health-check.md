# TASK-157 — Cross-App Costs & Contracts Local CLI Hardening & Portable `system_health_check.py`

- **Status:** COMPLETED & VERIFIED (Local-First Wave 4)
- **Date:** 2026-12-30
- **Owner:** `Wave4-Neon-4` (verified & committed by Orchestrator)

## Summary of Changes

1. **`scripts/validate_costs_contracts_outputs.py`**
   - Added `_resolve_services_yaml_path()` with automatic fallback from `ROOT / "services.yaml"` to `ROOT / "archive/services.yaml"` (or clean warning skip when absent instead of `FileNotFoundError`), plus `--framework-json`, `--full-scale-dir`, `--drafts-dir`, `--services-yaml`, and `--json` flags.
2. **`scripts/generate_costs_contracts_drafts.py`**
   - Hardened `_slug_to_output_path()` with strict `Path.resolve().is_relative_to(output_root.resolve())` containment rejecting traversal segments, backslashes, drive letters/schemes, and control/NUL chars.
   - Hardened `_render_page_markdown()` with safe YAML scalar serialization to prevent frontmatter injection.
   - Added offline-first `argparse` flags (`--offline`, `--live`, `--base-url`, `--package-json`, `--output-dir`, `--json`) and removed hardcoded `example.com` default.
3. **`scripts/build_full_scale_cost_contracts.py`**
   - Added offline-first `argparse` flags (`--offline`, `--live`, `--base-url`, `--package-json`, `--output-dir`, `--target-keywords`, `--target-topics`, `--max-spokes-per-cluster`, `--max-repository-terms`, `--json`) for fast deterministic local builds.
4. **`system_health_check.py`**
   - Replaced hardcoded user paths with dynamic `Path(__file__).resolve().parent`, env overrides (`OPENCODE_CONFIG_DIR`, `OPENCODE_PROJECT_DIR`), and CLI flags (`--config-dir`, `--project-dir`, `--report-path`, `--json`), with clean JSON stdout output and guaranteed SQLite handle cleanup.
5. **Regression Tests (`tests/test_costs_contracts_local_cli.py`, new)**
   - 32 offline `tmp_path`-isolated tests covering all 4 scripts end-to-end.

## Verification Evidence

- Command: `.\venv\Scripts\python.exe -m pytest tests/test_costs_contracts_local_cli.py tests/test_validate_costs_contracts_outputs.py tests/test_generate_drafts_script.py tests/test_full_scale_builder.py -q`
- Result: exit `0`, **`51 passed in 44.76s`**.
- Secret scan on diff: `0` matches. Zero GCP / cloud deploy / paid API calls.
