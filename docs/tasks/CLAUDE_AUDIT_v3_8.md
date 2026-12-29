# Directive for Antigravity: patch v3.8 -> v3.9

**From:** Claude (independent audit, read-only) | **Date:** 2026-12-27 | **Owner:** Yury
**Input (frozen, do not edit):** `full_enterprise_waterfall_v3_8_complete_review.json`
SHA-256 `36c08aa52d27e4eed9ad1cae94eb59f18f7bb86101bb280815869dd1f86d1255`, 1,314,694 bytes, 35,734 lines.

Your 15-point audit was re-run against the file: 14 confirmed, 1 partly (version drift: 3.6 readiness endpoint and v2 checkpoint not re-checked). Proceed with the patcher under the rules below.

## Rules

1. Do not modify the v3.8 file. Write output to a NEW file: `full_enterprise_waterfall_v3_9_patched.json`.
2. Before patching, `git add` + commit the v3.8 file so there is a diffable baseline. It is currently untracked.
3. Deliver two scripts in `scripts/`: `patch_v3_8_to_v3_9.py` (idempotent) and `validate_waterfall_spec.py` (read-only, exit code 1 on any failure).
4. No deploys, no Cloud Run / scheduler / GCS changes, no Langfuse prompt promotion as part of this task. Spec and scripts only.
5. Do not report "done" from stored counters. Every number in the final report must come from running `validate_waterfall_spec.py` on the v3.9 file.

## Patch list A: your own findings (all confirmed)

| # | Fix |
|---|---|
| A1 | Replace `legalai-480809` (6 strings; 4 are `gs://` bucket URIs) in `runtime_and_self_improvement_configurations` and `cloudrun_http_api_schemas` with `${GCP_PROJECT}` / `${GCS_ASSETS_BUCKET}` |
| A2 | `L5-911`: remove "Fish Audio", `s2.1-pro`, `drama-3` from `system_instruction` and `output_contract`; refer to the render tier instead |
| A3 | `multimodal_render_engine_profiles`: remove concrete model IDs (8 IDs duplicated); point to `external_runtime_routing_config` |
| A4 | Add `alibaba` and `happyhorse` to `external_runtime_routing_config.providers` |
| A5 | Add `L1-905` to `depends_on` of `L4-303`, `L4-909`, `L6-502`, `L6-515`, `L6-901`, `L6-902`, `L6-903` (or remove the token from the 6 deterministic nodes if they do not use it) |
| A6 | Fix 3 playbook references to retired columns: `L6-509` (main_service_page L6 overlay), `L4-355` (informational_blog L4 overlay), `L1-012` (regulated_ymyl compliance_guardrails) |
| A7 | Excel column 62 description: 92/82/70 and `NEEDS_POLISH`, matching scorer v3.2.0 |
| A8 | True peak: -1.5 dBTP everywhere (currently -1.0 in 5 places in render profiles) |
| A9 | `L4-907`: add `VAL_LIST_RANGE_10_15` to the registry, bind it, fix "at least 5 items" contract text |
| A10 | `excel_upload_rows`: add `site_base_url TEXT`; enum `multi_col_af` -> `multi_col_ag` |
| A11 | `external_runtime_routing_config.aliases`: drop or convert to pointer map (currently identical to `tiers`) |
| A12 | Normalise version tags to 3.9 (found: 3.2 in `$id` x2, DB, Excel, deliverables, Langflow; 3.4 routing; 3.0 render profiles; plus your 3.6 and v2 items) |
| A13 | 14 deterministic nodes: set `langfuse_prompt_name` and `approval_flow_trace_name` to null |
| A14 | `L1-000`: restrict Col A to `Key: Value` or JSON; make B..G the primary contract |

## Patch list B: found by Claude, missing from your audit

| # | Fix |
|---|---|
| B1 | `wiring_verification_audit` is wrong: it stores `undeclared_prompt_dependency_violations: 0` (real: 7) and `hardcoded_model_id_violations_in_columns: 0` (real: 1, `L5-911`). The validator must RECOMPUTE every counter from the data and write the computed values; no hand-entered zeros. |
| B2 | `L6-515.depends_on` omits `L5-905`, and also `L5-907`, `L5-908`, `L5-913`. For each: add it (as optional where the column is 2-archetype only) or document in `L6-515` why it is excluded. |
| B3 | Dead rules in `validation_rules_registry`: `VAL_LIST_MIN_1` and `val_non_empty` have zero references anywhere; `val_json`, `val_list_min_3`, `val_html_valid`, `val_min_3000` are referenced only by retired columns. Mark inactive or remove. |
| B4 | Capability regressions. A keyword scan of all 60 active columns finds no mention of: Open Graph / X card title and description (retired `og_title`, `og_description`, `x_title`, `x_description`) and author bio (retired `L4-355`). Neither is local-service specific. Restore both: either extend `L4-301`/`L4-302`/`L6-502` and `L4-910`, or add columns. State which you chose. |
| B5 | Also absent from active columns: SMS/push copy, review-request copy, Google Business post, localization pack, sales enablement pack, lead magnet, webinar/podcast, financing block. Do NOT restore automatically. List each as "intentionally dropped" or "to restore" for Yury to decide. |
| B6 | The `replaced_by` map is per stage, not per column (all 32 L5 columns point at `L5-901..L5-914`, including email/SMS/ad copy that those columns do not produce). Add a per-column `replacement_status`: `covered_by:<id>` or `dropped`. |
| B7 | Retired entries are stubs: original `system_instruction`, `dynamic_prompt`, `depends_on` and schemas were replaced by a template, so the four retirement reasons (3000-word local prompt, `planning_support_pack` cycle, L6 reading v1 columns) cannot be verified. State the exact git commit or file path where the ORIGINAL v2.7 235-column prompts survive. If they do not survive, say so plainly. |
| B8 | `full_v3_clean_60col_production_spec.json` and `full_235_columns_recheck_bundle_v2_7.json` were not found in the repo root, `.ai/artifacts` or git-tracked files. Give their full paths. |

## Validator must check (minimum)

- 60 active / 176 retired, no ID or name overlap; DAG acyclic
- every `{{row.Lx-xxx...}}` token in a column is in that column's `depends_on`
- no retired column ID referenced anywhere outside `retired_columns`
- no concrete model ID outside `external_runtime_routing_config`
- no `legalai-` string anywhere
- every model's provider exists in `providers`
- every rule ID used by an active column exists in the registry; no registry rule with zero active references
- min/max items in schema agree with bound list rules
- one true-peak value; one set of tier thresholds; one version string
- no dependency on a column absent from the dependent's `content_types`

## Report back

Append a section "Antigravity result" to this file with: output file path, size, SHA-256, validator output verbatim, answers to B4-B8, and anything you chose not to do and why. Claude will re-run an independent check on the v3.9 file.
