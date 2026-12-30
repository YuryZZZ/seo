# TASK-274 — Two-Business End-to-End Proof (`tests/test_evidence_to_publishable_article_e2e.py`)

- **Sprint**: Product Sprint 2 (`neon-5`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `tests/test_evidence_to_publishable_article_e2e.py`

## Summary
- End-to-end proof across two distinct businesses (UK construction consultancy + B2B cloud FinOps SaaS) sharing one SQLite Evidence Vault:
  1. Distinct, business-specific tailored interview questions per website.
  2. Before evidence: `L4-904 = INSUFFICIENT_EVIDENCE`, `L6-501 <= 69.9`, `L6-502 = BLOCKED`.
  3. After HTTP 403 fallback → local drop → tailored Q&A → Vault → `local_generate_article.py --evidence-file`: `L4-904 = PASS`, `L6-501 >= 80` (`100.0`), `L6-502 = READY_FOR_HUMAN_REVIEW`, real cited proof points rendered in both `article.md` & `article.html`, zero cross-domain leakage.

## Verification Evidence
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_local_evidence_interview_api.py waterfall-content-os/waterfall-content-os/tests/test_local_waterfall_server.py tests/test_evidence_to_publishable_article_e2e.py tests/test_waterfall_local_strict_json_gate.py -q`
  - Exit `0`: **`35 passed in 26.52s`** (`0 failed`, `0 skipped`, `0 warnings`).
