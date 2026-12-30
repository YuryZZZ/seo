# TASK-265 — Per-Website Evidence Extractor & Dynamic AI Question Generator (`evidence_interview_engine.py`)

- **Sprint**: Product Sprint 1 (`neon-1`)
- **Status**: VERIFIED & COMMITTED (`master`, local only — no push)
- **Owned files**:
  - `waterfall-content-os/waterfall-content-os/scripts/evidence_interview_engine.py`
  - `waterfall-content-os/waterfall-content-os/tests/test_evidence_interview_engine.py`

## Summary
- Built `evidence_interview_engine.py` (`evidence_interview_v1`):
  1. `extract_evidence_from_site_content(pages, site_url)` — extracts unverified candidate first-party evidence from JSON-LD and factual page text while building `site_profile` (brand, site_type, services, locations, page roles).
  2. `generate_tailored_questions(site_url, keyword, site_profile, extracted_evidence, existing_evidence, llm_callable=None)` — computes exact missing `L4-904` categories and generates site- & keyword-specific follow-up questions (AI-authored via `llm_callable` when provided, with site-context-aware deterministic fallback + sign-off prompts for unverified extracted claims).
  3. `compile_interview_answers_to_evidence(site_url, qa_pairs, verified_extracted)` — compiles verified answers into canonical 3-key `first_party_evidence` (`site_discovery.normalize_first_party_evidence`) with `l4_904_ready` and deterministic SHA-256.

## Verification Evidence
- `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_evidence_interview_engine.py waterfall-content-os/waterfall-content-os/tests/test_site_discovery.py -q`
  - Exit `0`: **`87 passed in 4.34s`** (`0 failed`, `0 skipped`, `0 warnings`).
