# TASK-123: Close v4.8.17 verification drift across the spec, field library, and 5-model council

**Status:** DONE (deployment and live-E2E-artifact persistence blocked by closed GCP billing account)
**Phase:** VALIDATED
**Priority:** HIGH
**Created:** 2026-12-29T21:42:00Z
**Skill:** qa-audit

## Goal
Make the v4.8.17 contract layer, Langflow council embedded catalog, exported artifacts, and verification claims reproducible and honest **without undoing the documented hybrid runtime decision** (rich field-library prompts plus production-spec input-contract gating). Left-to-right dependency auditing must check actual column order, and benchmark/deployment claims must be backed by persisted evidence. Then deploy when GCP billing is restored.

## Findings from the 2026-12-29 deep review
- `L6-502` (column AY) depends on `L6-901` (column BA): a same-stage rightward edge. The DAG is acyclic and the runner topo-sorts within a stage, but `waterfall_v2_cloudrun_server.py` sets `strict_left_to_right_order=true` by checking only stage levels (`col_level[d] > lvl`), so the audit misses it.
- The Langflow council flow metadata and embedded catalog are v4.8.11, while the production spec is v4.8.17. Embedded `active_fields` differ from the current library on L4-910, L5-913, and L6-502 (missing recent `depends_on` and prompt updates).
- By binding owner decision, runtime prompts come from `field_library_v2.json` (Langfuse evolved prompts remain part of that layer); `full_v3_clean_60col_production_spec.json` supplies input-contract gating. All 60 active columns differ between the two prompt layers; this hybrid split is intentional and documented in code, but easy to conflate. Do not equalize or migrate the prompt layers.
- The persisted `data/reports/five_model_council_selfcheck_report.json` is `dry_run: true`; the previously cited live scores (0.9569 / 0.9534) are not persisted in the repo.
- The recorded benchmark `46/46` is consistent with text-only Phase 1 (60 active minus 14 L5 media columns), not 60/60. Its manifest does not label it as text-only.
- The spec's release manifest names `seo-waterfall-v2-runner-00016-2nx`; the live service reported revision `00024-2n2`. `L7-608` in the spec contains a three-segment token (`{{row.L6-502.human_review.approved_by}}`) that the server's two-segment `_ROW_REF_RE` does not match.
- Verified good: 236 = 60 active + 176 retired; DAG acyclic; 60/60 active IDs match CSV; 60/60 Draft 2020-12 `value_json_schema`; 11 escalation-eligible council columns; no concrete model IDs in active columns; contract validator 60 passed/0 failed; v4.8.17 check-only PASS; 33/33 council tests passed.

## Steps
- [x] Inspect the current working tree first. The uncommitted `field_library_v2.json` update (depends_on/tokens for L4-910, L5-913, L6-502) was preserved.
- [x] Refresh the Langflow 5-model council: re-embedded the 60-field catalog from `field_library_v2.json`, bumped architecture/contract to 4.8.17, re-exported the flow, and added a parity test covering active IDs, `depends_on`, prompts, schemas, and version metadata.
- [x] Fix the left-to-right audit gap: reordered the field library, production specs, Excel template/spec, approval manifest, and L6 contracts so L6-901 precedes L6-502 (Excel columns AZ/BA); the audit now checks actual active-column indices via `_strict_ltr_dependency_violations`; regression test added.
- [x] Make the hybrid prompt-layer split explicit: documented the field library as runtime prompt source and the production spec as the input-contract/gating layer in the runtime README and `waterfall-contracts/CONTRACT_FORMAT.md`; added a test asserting the layers stay distinct while rich prompts still render.
- [x] Label the 46/46 benchmark as Phase 1 text-only (60 active minus 14 L5 media columns = 46/46, not 60/60), with explicit artifact-provenance and not-persisted qualifiers in all production-spec manifests; reconciled the release manifest to the verified live revision `seo-waterfall-v2-runner-00024-2n2` (100% traffic).
- [ ] Persist a real E2E artifact (L4 outputs, L6-501 report, score/trace) — **BLOCKED**: requires an authorised live provider run; the GCP billing account is closed and paid provider calls were not authorised for this cycle. No dry-run artifact was substituted for live evidence.
- [x] Validate: `python -m pytest waterfall-content-os/waterfall-content-os/tests -q` → **374 passed** at task close (and **380 passed in 61.49s** after concurrent TASK-124 freshness tests landed); `waterfall-contracts` unittest discovery → **191 tests, OK (1 skipped)**; `validate_contracts.py` → **60 passed, 0 failed**; `claude_validate_waterfall_spec.py` → **27 passed, 0 failed**; `patch_and_validate_waterfall_v4_8_17_spec.py --check-only` → 0 pending/0 errors on all four specs.
- [x] Deployment: re-checked `gcloud beta billing projects describe leadenrich-a2b9d` (**billingEnabled: true**) but `gcloud beta billing accounts describe 015094-392C87-F3FF6E` reports **open=False**, and Cloud Scheduler returns `BILLING_DISABLED`. The verified tree was **not deployed**; live state remains revision `00024-2n2` (100% traffic). Authenticated `GET /health` returned HTTP 500.

## Verification
- [x] New council embedded-catalog parity test passes against v4.8.17.
- [x] Left-to-right audit regression test detects a rightward same-stage dependency and passes on the reordered production spec.
- [x] Contract validator: 60 passed, 0 failed; spec check-only: PASS.
- [x] Targeted pytest suites pass without regressions (full suite 374 passed at task close; **380 passed in 61.49s** after concurrent TASK-124 freshness tests).
- [x] Live deployment is explicitly recorded as blocked (closed billing account; Cloud Scheduler `BILLING_DISABLED`; authenticated `/health` 500). The live revision was not changed.

## Known Blocker (as of 2026-12-29T21:40Z)
Project `leadenrich-a2b9d` is linked to billing account `015094-392C87-F3FF6E` (closed), and Cloud Scheduler returns `BILLING_DISABLED`; the recorded runner URL currently returns HTTP 503. Restoring or relinking billing is a user/account-owner action — do not change billing autonomously.

**Re-checked 2026-12-29T22:08Z:** `gcloud beta billing projects describe leadenrich-a2b9d` now prints `billingEnabled: true`, but `gcloud beta billing accounts describe 015094-392C87-F3FF6E` prints `open: False` and Cloud Scheduler still returns `BILLING_DISABLED`; authenticated `GET /health` on the runner returned HTTP 500. Relinking billing remains a user/account-owner action.

## Implementation result (2026-12-29T22:12Z)

- **Council 4.8.17:** exporter constants bumped to `4.8.17` / `2026.12-v4.8.17`; the re-exported Langflow flow embeds the 60-field catalog from the current `field_library_v2.json` (L4-910, L5-913, L6-502 fixes included). New parity test compares all embedded `active_fields` (IDs, names, levels, `depends_on`, schemas, prompts, `system_instruction`) and catalog ID/level maps with the library.
- **Left-to-right audit:** added `_strict_ltr_dependency_violations` in `waterfall_v2_cloudrun_server.py`; `strict_left_to_right_order` and `GET /v2/column-wiring-audit` now use actual active-column indices and report `strict_left_to_right_violations`. The library, the three production specs, the 235-column alias bundle, the Excel intake spec/CSV, the 5-agent approval manifest, and `waterfall-contracts/contracts/L6.json` now order L6-501 → L6-515 → L6-901 → L6-502 → L6-902…; Excel L6-901 is AZ and L6-502 is BA.
- **Hybrid split:** runtime README and `waterfall-contracts/CONTRACT_FORMAT.md` state that `field_library_v2.json` is the runtime prompt source and the production spec is the input/output contract gating layer; regression test asserts the two prompt layers are not equalized while `render_dynamic_prompt` uses the rich library prompt.
- **Provenance:** all four spec manifests label the benchmark `Phase 1 text-only`, `46/46 = 60 active minus 14 L5 media columns`, and `live_artifact_persisted: false`; release manifests now agree on verified live revision `seo-waterfall-v2-runner-00024-2n2` (digest `sha256:770d104a5c25b6fa43bd3646fe4cd1b22d1d62849e013fef61d164f9d662755c`) and released time 2026-12-29T18:03:00Z. `data/reports/README.md` records the dry-run status of the persisted selfcheck report.
- **Not done:** real E2E artifact persistence and deployment (both blocked by the closed billing account / unauthorised paid live run).

## Cycle 6 finalization (2026-12-29T22:46Z)

- **Patcher release-manifest fix:** `scripts/patch_and_validate_waterfall_v4_8_17_spec.py` now patches `deployed_cloud_run_revisions["seo-waterfall-v2-runner"]` (`latest_ready_revision: seo-waterfall-v2-runner-00024-2n2`, `image_digest: sha256:770d104a5c25b6fa43bd3646fe4cd1b22d1d62849e013fef61d164f9d662755c`), eliminating the 45 `v4.8.17 post-build validation failed` errors (previous mismatch: `seo-waterfall-v2-runner-00016-2nx`, `image_digest` `None`). `apply` and `--check-only` both pass with `0 changes / 0 pending / 0 errors` across all four specs.
- **Hybrid prompt-layer test alignment:** `tests/test_enterprise_waterfall_v2.py` now checks the runtime layer (`l7_608["row_ref_tokens"]` includes `L6-502.unified_publish_manifest`) and the production spec's `dynamic_prompt` separately (contains 3-segment `{{row.L6-502.human_review.approved_by}}`, extracted as `("L6-502", "human_review.approved_by")` by `_ROW_REF_RE`), preserving the intentional hybrid split without equalising prompts.
- **Narrow stage-level DAG exception documented:** after reordering L6-901 before L6-502 (Excel AZ/BA), active columns satisfy strict left-to-right order (`_strict_ltr_dependency_violations` checks actual active-column indices). Within-stage topological sort remains supported for DAG execution operations, while DAG acyclicity is verified separately (236 = 60 active + 176 retired; acyclic).
- **Verification (observed):**
  - Full waterfall pytest: `python -m pytest waterfall-content-os/waterfall-content-os/tests -q` → **380 passed in 61.49s** (includes 6 TASK-124 freshness tests; TASK-123 subset 374).
  - Targeted wiring audit test: `test_column_wiring_audit_60_columns_and_per_row_hydration` → **1 passed in 1.84s**.
  - Contract unittest: `PYTHONPATH=waterfall-contracts python -m unittest discover -s waterfall-contracts/tests -q` → **191 tests OK (skipped=1) in 7.955s**.
  - Contract validator: `validate_contracts.py --spec ...full_v3_clean_60col_production_spec.json --contracts waterfall-contracts/contracts` → **60 passed, 0 failed**.
  - Spec validator: `scripts/claude_validate_waterfall_spec.py ...full_v3_clean_60col_production_spec.json --json` → **27 passed, 0 failed**.
  - Patcher: `apply` → all 4 specs `[PASS] | applied_changes=0 | errors=0` (`full_v3_clean_60col_production_spec.json` sha256 `116a17e730777409801a975f49d7a1e9c81378151d8a8dc9de08fbf02a922041`; `full_235_columns_recheck_bundle_v2_7.json` sha256 `aa835ca01131cb0f36bf98219c8a2102af39f468712c449faafdd84c1bef7250`; audit_clean and complete_review same sha256); `--check-only` → all 4 specs `[PASS] (check-only) | pending_changes=0 | errors=0`.
  - Council exporter: `export_langflow_v2_5model_council_flow.py` → `status: ok`, `architecture_version: 4.8.17`, `contract_version: 2026.12-v4.8.17`, `active_field_count: 60`, stage counts `{"L1":10,"L2":6,"L3":5,"L4":14,"L5":14,"L6":7,"L7":4}`, `flow_node_count: 10`, `flow_edge_count: 13`, `zero_hardcoded_model_ids: true`, `defer_media: true`, `text_only: true`, `never_fail_guard: true`.
- **Deployment blocker (unchanged):** `gcloud beta billing projects describe leadenrich-a2b9d` → `billingEnabled: true`; `gcloud beta billing accounts describe 015094-392C87-F3FF6E` → `open=False`. Live runner remains `seo-waterfall-v2-runner-00024-2n2` (100% traffic). No billing relink, no live deploy, and no paid provider probe were executed; real E2E artifact persistence remains **BLOCKED / unverified**.

## Done Criteria
The council embedded catalog, production-spec contract metadata, library, and audit agree on v4.8.17 (while the intentional hybrid prompt split is documented and tested); the parity and left-to-right tests pass; benchmark/live claims are evidenced or accurately qualified; and deployment is verified or honestly recorded as blocked. Update `docs/CURRENT_STATUS.md` at every phase transition.
