# TASK-279 — Wire Per-Website AI Evidence Discovery & Interview APIs into Cloud Run `waterfall_v2_cloudrun_server.py`

- **Sprint**: Live Cloud Production Sprint (`neon-1` + coordinator)
- **Status**: VERIFIED, COMMITTED & PUSHED (`origin/master`)
- **Owned files**:
  - `waterfall-content-os/waterfall-content-os/scripts/waterfall_v2_cloudrun_server.py`
  - `waterfall-content-os/waterfall-content-os/tests/test_cloudrun_evidence_interview_api.py`

## Summary
- Wired `POST /v2/evidence/ingest`, `POST /v2/evidence/interview/submit`, `GET /v2/evidence/vault`, and `DELETE /v2/evidence/vault` (+ `do_DELETE`) directly into Cloud Run's `waterfall_v2_cloudrun_server.py`, supporting both polite 403-resilient crawling and inline `pages` payloads for cloud clients when target sites return HTTP 403.
- Preserved 60/60 `_audit_column_wiring` and `GET /health`.

## Verification Evidence
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_cloudrun_evidence_interview_api.py waterfall-content-os/waterfall-content-os/tests/test_enterprise_waterfall_v2.py -q`
  - Exit `0`: **`173 passed in 69.07s`** (`0 failed`, `0 skipped`, `0 warnings`).
