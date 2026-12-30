# TASK-275 — Wire Optional Live `local_llm_router` AI Question Authoring into `/v2/evidence/ingest` & `local_evidence_interview_cli.py`

- **Sprint**: Product Sprint 3 (`neon-1`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `waterfall-content-os/waterfall-content-os/scripts/run_local_waterfall_server.py`
  - `scripts/local_evidence_interview_cli.py`
  - `waterfall-content-os/waterfall-content-os/tests/test_local_evidence_interview_api.py`
  - `tests/test_local_evidence_interview_cli.py`

## Summary
- Added `use_ai_questions` & `llm_model` to `POST /v2/evidence/ingest` and `--use-ai-questions` / `--llm-model` to `scripts/local_evidence_interview_cli.py`, routing live AI question authoring through `LocalLLMRouter` with automatic graceful fallback to site-specific deterministic questions when offline/unconfigured (and rejecting prohibited LegalAI SFT models).

## Verification Evidence
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_local_evidence_interview_api.py tests/test_local_evidence_interview_cli.py tests/test_waterfall_local_strict_json_gate.py -q`
  - Exit `0`: **`36 passed in 13.79s`** (`0 failed`, `0 skipped`, `0 warnings`).
