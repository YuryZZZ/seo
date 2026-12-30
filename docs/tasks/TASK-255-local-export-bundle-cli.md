# TASK-255 — Standalone Offline Local Handoff Bundle Packager CLI (`scripts/local_export_bundle.py`)

- **Wave**: 23 (`neon-5`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/local_export_bundle.py`
  - `tests/test_local_export_bundle.py`

## Summary
- Built stdlib-only offline CLI `scripts/local_export_bundle.py` packaging local Search Silo brief (`--brief`), Waterfall article (`--article`), Root SEO audit (`--audit`), optional `local_doctor` snapshot (`--doctor` / `--include-doctor`), and `--extra` artifacts into a deterministic offline handoff directory with:
  1. `bundle_manifest.json` (`local_handoff_bundle_v1`, strict RFC-8259 `allow_nan=False`, SHA-256 checksums, UTC ISO-8601 timestamp, `zero_gcp: true`).
  2. `HANDOFF_SUMMARY.md` (human-readable summary with portable relative links and checksum table).
- Supports `--verify <bundle_dir>` (SHA-256 & path-traversal integrity check) and `--json`, hardened against null bytes, traversal, corrupt JSON, and non-finite floats.
- Added 15 tests in `tests/test_local_export_bundle.py`.

## Verification Evidence
- `python -m pytest tests/test_local_export_bundle.py tests/test_local_scripts_zero_utcnow_gate.py -q`
  - Exit `0`: **`33 passed in 13.57s`** (`0 failed`, `0 skipped`, `0 warnings`).
