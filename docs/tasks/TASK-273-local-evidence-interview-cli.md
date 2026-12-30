# TASK-273 — Interactive & Batch Terminal CLI (`scripts/local_evidence_interview_cli.py`)

- **Sprint**: Product Sprint 2 (`neon-4`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `scripts/local_evidence_interview_cli.py`
  - `tests/test_local_evidence_interview_cli.py`

## Summary
- Built operator CLI `scripts/local_evidence_interview_cli.py` supporting `--site-url`, `--keyword`, `--local-files`, `--crawl`, `--answers-file`, `--interactive`, `--verify-extracted`, `--vault-dir`, `--export-evidence`, `--require-ready`, and `--json`.
- Chains `site_evidence_crawler` → `evidence_interview_engine` → `LocalStateStore` Evidence Vault → `l4_904_evidence_gate`, exporting canonical `first_party_evidence.json` directly consumable by `local_generate_article.py --evidence-file`.
- Added 23 tests covering batch/interactive/403-fallback flows, vault reuse, malformed URL/path/non-finite JSON rejections, and AST hygiene.

## Verification Evidence
- `python -m pytest tests/test_local_evidence_interview_cli.py tests/test_local_scripts_zero_utcnow_gate.py -q`
  - Exit `0`: **`41 passed in 6.80s`** (`0 failed`, `0 skipped`, `0 warnings`).
