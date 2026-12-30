# TASK-149 — Autonomous Site Discovery Plan & First-Party Evidence Normalization

- **Status:** COMPLETED & VERIFIED (Local-First Wave 3)
- **Date:** 2026-12-30
- **Owner:** Wave 3 `neon-1` (quota hit 429) — completed, tested and merged locally by Orchestrator

## Summary of Changes

1. **Deterministic Site Discovery Module (`waterfall-content-os/waterfall-content-os/scripts/site_discovery.py`, stdlib-only)**
   - Schema version `site_discovery_v1`; deterministic, offline, zero-network, zero-LLM.
   - `SITE_TYPES` (6 categories) and `EVIDENCE_CATEGORIES` (13 categories).
   - `normalize_evidence_type`, `normalize_first_party_evidence`, `classify_evidence_text`: normalize arbitrary intake evidence (lists of strings/dicts, single dicts, mixed payloads) into schema-compliant `{type, statement, source}` entries without fabricating facts.
   - `build_site_discovery_plan` (alias `build_discovery_plan`): builds a metadata-only discovery plan tailored to each site/content type (no site-specific hardcoded answers).
   - `format_site_discovery_prompt_block`: renders the plan as a bounded prompt block (`max_chars`, default 2000); returns empty string for non-dict / `None` / non-positive limit; enforces the hard style rule that source/blocks never contain `FORBIDDEN_SEQ` or the unresolved `:pending]` token.
2. **Runner Integration (`waterfall-content-os/waterfall-content-os/scripts/run_enterprise_waterfall_7stage.py`, +72 / -2 lines across 5 hunks)**
   - Module cache + `_get_site_discovery_module()` dynamic loader.
   - `parse_excel_intake_row` widening for normalized intake shapes.
   - `render_dynamic_prompt`: injects the `SITE DISCOVERY PLAN (metadata only; ...)` block for discovery-stage fields `L4-904` and `L4-910`.
   - `execute_deterministic_tool_node`: normalizes `first_party_evidence` for non-list inputs on `L1-000` for both non-contracted and contracted (`input_contract.reads == []`) paths, producing schema-valid output per `contracts/L1.json` (`validate_contract_output("L1-000", out, contract=col)` -> `(True, [])`).
   - `run_stage`: provenance normalization for stage inputs.
3. **Regression Tests (`waterfall-content-os/waterfall-content-os/tests/test_site_discovery.py`, 78 tests)**
   - Covers normalization helpers, type/category invariants, plan building across all 6 site types, prompt block truncation/style rules, `parse_excel_intake_row`, `render_dynamic_prompt` isolation of the discovery block (metadata only; no raw first-party statement/source leakage, no `:pending]`, no `FORBIDDEN_SEQ` inside the discovery block), and L1-000 contracted + non-contracted normalization.

## Verification Evidence

- Command: `python -m pytest waterfall-content-os/waterfall-content-os/tests/test_site_discovery.py waterfall-content-os/waterfall-content-os/tests/test_patch_and_validate_l5_908_alignment.py -q` -> exit `0`, **`82 passed in 2.29s`** (`78` site-discovery tests + `4` TASK-148 tests).
- Zero GCP / gcloud / cloud deploy / paid API calls; local PC only.
