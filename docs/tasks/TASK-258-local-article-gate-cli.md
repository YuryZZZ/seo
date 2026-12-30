# TASK-258 — Standalone Offline Waterfall Article Quality Gate CLI (`scripts/local_article_gate_cli.py`)

- **Wave**: 24 (`neon-3`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/local_article_gate_cli.py`
  - `tests/test_local_article_gate_cli.py`

## Summary
- Built stdlib-only offline Python CLI `scripts/local_article_gate_cli.py` evaluating local Waterfall article Markdown or JSON against 7 deterministic offline SEO/GEO quality gates (`strict_json_format`, `word_count_floor`, `h1_uniqueness`, `h2_structure`, `meta_title_bounds`, `meta_description_bounds`, `no_forbidden_placeholders`), emitting strict RFC-8259 JSON (`local_article_gate_v1`, `allow_nan=False`, SHA-256 file & content fingerprints, UTC ISO-8601 timestamp).
- Hardened against null bytes, control chars, `..` traversal, base-dir escape, invalid UTF-8, and non-finite `--min-score`.
- Added 19 tests in `tests/test_local_article_gate_cli.py`.

## Verification Evidence
- `python -m pytest tests/test_local_site_audit_cli.py tests/test_local_article_gate_cli.py tests/test_local_scripts_zero_utcnow_gate.py -q`
  - Exit `0`: **`53 passed in 10.25s`** (`16` + `19` + `18`; `0 failed`, `0 skipped`, `0 warnings`).
