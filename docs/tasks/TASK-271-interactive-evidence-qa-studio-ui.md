# TASK-271 — Interactive Per-Website Evidence Intake, Q&A Interview & Vault UI in `local_studio_ui.py`

- **Sprint**: Product Sprint 2 (`neon-2`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `waterfall-content-os/waterfall-content-os/scripts/local_studio_ui.py`
  - `waterfall-content-os/waterfall-content-os/tests/test_local_studio_ui.py`

## Summary
- Upgraded `#site_discovery_panel` in Waterfall Studio (`local_studio_ui.py`) with `#evidence_interview_workflow` (strictly `innerHTML = 0`, `node --check` clean):
  - Site URL, target keyword, local HTML/MD/TXT file/folder drop (`#ev_local_paths`), crawl toggle, and `POST /v2/evidence/ingest` with 403 fallback banner (`#ev_blocked_banner`).
  - Interactive Extracted Evidence Verification checkboxes (`#ev_extracted_list`) and editable Tailored Q&A Interview form (`#ev_questions_form`).
  - `POST /v2/evidence/interview/submit` with live `L4-904`, `L6-501`, `L6-502` readiness badges and actionable gaps.
  - `GET`/`DELETE /v2/evidence/vault` loader + `#use_vault_evidence_toggle` wired into `POST /v2/generate-masterpiece`.

## Verification Evidence
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_local_studio_ui.py tests/test_all_local_web_uis_zero_innerhtml_gate.py tests/test_waterfall_local_strict_json_gate.py -q`
  - Exit `0`: **`32 passed in 6.51s`** (`0 failed`, `0 skipped`, `0 warnings`).
