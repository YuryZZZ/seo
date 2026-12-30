# TASK-257 — Standalone Offline Local Site Audit CLI (`scripts/local_site_audit_cli.py`)

- **Wave**: 24 (`neon-2`, zero GCP / local PC only)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/local_site_audit_cli.py`
  - `tests/test_local_site_audit_cli.py`

## Summary
- Built stdlib-only offline Python CLI `scripts/local_site_audit_cli.py` auditing local HTML files (`--html-file`, repeatable) and/or target `--url` (strictly guarded `urlparse`+`.port`, zero live HTTP calls) across title, meta description, canonical, H1–H6 hierarchy, word count, internal/external link hygiene, strict RFC-8259 JSON-LD parsing, image `alt` coverage, and URL hygiene.
- Writes `site_audit.json` (`local_site_audit_v1`, `allow_nan=False`, UTC ISO-8601, directly consumable by `scripts/local_export_bundle.py --audit`) and portable `SITE_AUDIT_REPORT.md` (zero `file:///` links).
- Added 16 tests in `tests/test_local_site_audit_cli.py` incl. round-trip SHA-256 packaging with `local_export_bundle.py` and AST hygiene gate.

## Verification Evidence
- `python -m pytest tests/test_local_site_audit_cli.py tests/test_local_article_gate_cli.py tests/test_local_scripts_zero_utcnow_gate.py -q`
  - Exit `0`: **`53 passed in 10.25s`** (`16` + `19` + `18`; `0 failed`, `0 skipped`, `0 warnings`).
