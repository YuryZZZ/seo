# TASK-270 — Wire Evidence Vault & Interactive Interview HTTP APIs into `run_local_waterfall_server.py`

- **Sprint**: Product Sprint 2 (`neon-1`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `waterfall-content-os/waterfall-content-os/scripts/run_local_waterfall_server.py`
  - `waterfall-content-os/waterfall-content-os/tests/test_local_evidence_interview_api.py`

## Summary
- Wired live HTTP endpoints on `run_local_waterfall_server.py`:
  - `POST /v2/evidence/ingest` (local drop or 403-resilient crawl → candidate extraction → tailored questions → SQLite vault & session)
  - `POST /v2/evidence/interview/submit` (compile verified evidence → SQLite vault → `l4_904_evidence_gate` readiness)
  - `GET /v2/evidence/vault` & `DELETE /v2/evidence/vault` (+ `do_DELETE` & CORS `DELETE`)
  - `use_vault_evidence: true` on `POST /v2/generate-masterpiece` injecting verified vault evidence into `L1-000`
- Added 6 tests including live `ThreadingHTTPServer` HTTP roundtrips and 400/405 guards.

## Verification Evidence
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_local_evidence_interview_api.py waterfall-content-os/waterfall-content-os/tests/test_local_waterfall_server.py tests/test_evidence_to_publishable_article_e2e.py tests/test_waterfall_local_strict_json_gate.py -q`
  - Exit `0`: **`35 passed in 26.52s`** (`0 failed`, `0 skipped`, `0 warnings`).
