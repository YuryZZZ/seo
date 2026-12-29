# TASK-124: Research-brief freshness provenance, stale-brief gate, and L1-902 brief-date grounding

**Status:** DONE (deployment blocked by closed GCP billing account)
**Phase:** VALIDATED
**Priority:** HIGH
**Created:** 2026-12-29T22:32:00Z
**Skill:** orchestrator-loop (RESEARCH → TASK → DEVELOP → VALIDATE → DEPLOY)

## Goal
Make the SEO Waterfall use the research brief's `generated_at` as real provenance:
surface freshness in the brief metadata, stop research-gated columns from silently consuming stale research,
and ground the deterministic L1-902 update-window tag in the brief's generation date as the v4.8.17
production contract requires. This is additive to the owner's hybrid runtime decision:
the rich field-library prompts and Langfuse evolved-prompt loop remain unchanged, production input
contracts continue to gate required research/user-input reads, and the five-agent prompt approval stays advisory.

## Gap found in the current tree (2026-12-29)
- The Search Silo brief already emits `generated_at` (`search_silo/export_brief.py`), and the v4.8.17
  production spec's L1-902 contract says: `Resolve analysis_date ... from research_brief.generated_at when
  present, or the runtime analysis_date otherwise.` The runtime never reads `generated_at`:
  `check_research_brief_gate` only checks `missing_data` / `data_completeness`, and the L1-902
  deterministic tool always calls `check_google_update_window(analysis_date)` with the runtime date.
- Neither `research_brief_meta` nor `run_pipeline` reports brief age or freshness, so an operator cannot
  tell whether the research snapshot is days or months old. A stale brief runs every research column silently.
- `check_research_brief_gate` and `_state_context_maps` do not propagate `generated_at`, so the only
  identity check is keyword/site; there is no time-integrity check.

## Scope
- Add `_parse_research_brief_generated_at` / `_brief_generated_at_date` / `_research_brief_freshness`
  helpers (UTC date, age in days, statuses `FRESH`, `STALE`, `UNKNOWN`, `FUTURE`).
- Gate research-gated columns (`L2-101`, `L2-102`, `L2-901`, `L2-902`, `L3-901`, `L3-902`, `L4-910`) when
  a parseable `generated_at` is older than `WATERFALL_RESEARCH_BRIEF_MAX_AGE_DAYS` (default **30 days**):
  return `INSUFFICIENT_DATA: research_brief stale: ...` through the existing research gate.
  Absent/unparseable timestamps stay `UNKNOWN` and do not block (legacy briefs keep working).
  `WATERFALL_ALLOW_STALE_RESEARCH_BRIEF=true` is the explicit bypass; staleness remains visible in metadata.
  No clock/date is invented and no Search Console/paid provider access is required.
- Expose `freshness` inside `research_brief_meta` and `research_brief_freshness` on the `run_pipeline` result.
- Anchor the deterministic L1-902 update-window tag to `research_brief.generated_at` when present
  (fallback: runtime `analysis_date`), and expose the chosen date source in pipeline state and the
  `run_pipeline` result rather than adding non-contract keys to the L1-902 output.
  The field-library prompt text and the production spec prompt are not rewritten or equalized.
- Add regression coverage for fresh/stale/unknown/future/malformed timestamps, env override, metadata,
  L1-902 grounding/fallback, and a research-gated stage run blocked by a stale brief.

## Non-goals / preserved decisions
- Do not migrate prompts to strict contract-shaped prompts or outputs.
- Do not change the 60 active columns, contracts, benchmark labels, or release manifests.
- Do not deploy/relink billing or call paid providers this cycle.
- Do not redo the completed documentation-compliance pass.

## Verification (2026-12-29T22:56Z)
- New regression file: `waterfall-content-os/waterfall-content-os/tests/test_research_brief_freshness.py` (7 passed):
  fresh/stale/unknown/future/malformed parsing, stale gate + env overrides, metadata exposure,
  L1-902 brief-date grounding/fallback, contract-safe provenance placement, and a research-gated
  stage blocked by a stale brief.
- `python -m pytest waterfall-content-os/waterfall-content-os/tests -q` → **381 passed**.
- `python -m unittest discover -s tests` (from `waterfall-contracts`) → **191 tests, OK (1 skipped)**.
- `waterfall-contracts/scripts/validate_contracts.py --spec ../full_enterprise_waterfall_v4_8_audit_clean.json --contracts contracts --brief spec/BRIEF_FIELDS.md` → **60 passed, 0 failed**.
- `scripts/claude_validate_waterfall_spec.py full_enterprise_waterfall_v4_8_audit_clean.json` → **27 passed, 0 failed**.
- `scripts/patch_and_validate_waterfall_v4_8_17_spec.py --check-only` → **0 pending / 0 errors** on all four specs.
- Focused TASK-124 + brief/gate suites (`test_research_brief_freshness.py`,
  `test_research_brief_and_direct_llm.py`, `test_waterfall_brief_and_runtime.py`,
  `test_insufficient_evidence_gate.py`) → **34 passed**; `test_contract_enforcement.py` is covered by the full suite.

## Implementation result (2026-12-29T22:56Z)
- `check_research_brief_gate` now evaluates `_research_brief_freshness` and blocks research-gated
  columns with `INSUFFICIENT_DATA: research_brief stale: ...` when a parseable `generated_at` is older
  than `WATERFALL_RESEARCH_BRIEF_MAX_AGE_DAYS` (default 30). Missing/malformed timestamps stay
  `UNKNOWN` (no block, legacy-safe); `WATERFALL_ALLOW_STALE_RESEARCH_BRIEF=true` bypasses the gate
  while leaving the stale status visible. No reference date is fabricated: the default reference is
  the current UTC date; tests inject an explicit reference date.
- `research_brief_meta.freshness` exposes `generated_at`, `reference_date`, `max_age_days`, `age_days`,
  `status` (`FRESH` / `STALE` / `UNKNOWN` / `FUTURE`), and `stale`; `run_pipeline` now returns
  `research_brief_freshness` alongside the existing `google_update_window`.
- The deterministic L1-902 tag is built by `_resolve_update_window_tag`: `research_brief.generated_at`
  is used when present, otherwise the runtime `analysis_date`. The tag's `analysis_date` is that date
  and its key set stays within the production L1-902 output schema; the chosen source and brief
  timestamp are stored on pipeline state and exposed as `run_pipeline` → `google_update_window_provenance`.
  The tag/date is established in `init_pipeline_state`, stage-start fallback, resume path, and the
  L1-902 tool itself.
- The field-library prompts, production-spec prompts, Langfuse evolved-prompt path, 60 active columns,
  contracts, benchmark labels, release manifests, and five-agent advisory approval are unchanged.

## Deployment / blocker (re-checked 2026-12-29T22:30Z)
- `gcloud beta billing projects describe leadenrich-a2b9d` → `billingEnabled: true`; the linked account
  `015094-392C87-F3FF6E` still reports `open: False`. No deployment was attempted and live state was not
  altered. `gcloud run services describe seo-waterfall-v2-runner --region=europe-west2 --project=leadenrich-a2b9d`
  shows ready/traffic revision `seo-waterfall-v2-runner-00024-2n2` at 100%.
- **Next action:** account owner restores/reopens billing, then deploy the verified tree with the
  documented Cloud Build command and verify the new revision. This source tree's freshness gate and
  L1-902 grounding therefore remain undeployed until that external action.

## Done criteria
Stale research is blocked and visible, fresh/legacy briefs behave as documented, L1-902 uses brief
generation time when available, all tests and validators pass, and the status/compliance/review docs
and task record carry the evidence and the current deployment blocker.
