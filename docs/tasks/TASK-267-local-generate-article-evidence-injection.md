# TASK-267 — First-Party Evidence Injection into `local_generate_article.py` (`L1-000` -> `L4-904` -> `L6-501`/`L6-502`)

- **Sprint**: Product Sprint 1 (`neon-3`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `waterfall-content-os/waterfall-content-os/scripts/local_generate_article.py`
  - `waterfall-content-os/waterfall-content-os/tests/test_local_generate_article_with_evidence.py`

## Summary
- Added `--evidence-file` and `--site-url` to `local_generate_article.py`, normalizing verified first-party evidence via `site_discovery`, injecting cited proof points into `L1-000` and `L4-904` before deliverable compilation (so `article.md` & `article.html` contain real cited proof points), and recording `l4_904_status`, `l6_501_evidence_readiness`, and `l6_502_publish_gate` (`READY_FOR_HUMAN_REVIEW` / `BLOCKED`, never auto-published) in `summary.json` and `audit_and_score.json`.
- Added 18 tests covering verified evidence pass, unverified/missing/unsourced blocking, non-finite JSON, traversal, and malformed URL rejection.

## Verification Evidence
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_local_generate_article_with_evidence.py waterfall-content-os/waterfall-content-os/tests/test_waterfall_local_scripts_hardening.py tests/test_waterfall_local_strict_json_gate.py -q`
  - Exit `0`: **`36 passed in 9.12s`** (`0 failed`, `0 skipped`, `0 warnings`).
