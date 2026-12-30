# SEO Waterfall v4.8 — Documentation Compliance Matrix

**Date:** 2026-12-29 (Europe/London)  
**Scope:** first-party README/MD/TXT files used to discuss the SEO Waterfall v4.8 runtime, plus the search-silo pipeline handshake and the production data/contract references.  
**State:** source tree aligned and verified (TASK-128, 2026-12-29T23:31Z; TASK-133 Search Silo silo-map origin integrity, 2026-12-30T00:58Z); deployment of the current source tree is blocked because the `leadenrich-a2b9d` linked billing account is closed and Cloud Scheduler returns `BILLING_DISABLED`. Live revisions `seo-waterfall-v2-runner-00024-2n2` and `search-silo-api-00049-zlg` therefore predate the hybrid contract-input gate, brief-identity, research-brief freshness, release-bundle integrity, public-origin integrity, and silo-map origin changes in the current tree.

## Decisions applied

| Decision | Choice | Consequence |
|---|---|---|
| Contract policy | **Hybrid production** | Keep the rich field-library prompts and Langfuse evolved-prompt loop. Production input contracts gate required `research_brief` / `user_input` reads in live stages and reject a mismatched brief keyword or site. |
| Legacy Node/TS docs | **Mark legacy** | The 14 app scaffold docs carry an explicit non-production banner; the README no longer presents them as the production development path. |
| Five-agent prompt approval | **Advisory loop** | It remains a self-improvement/approval workflow and is not a blocking generation gate. Evolved prompts are consumed when production-labelled. |

## Document matrix

| Document | Claim / requirement checked | Resolution | Evidence |
|---|---|---|---|
| `README.md` (production top banner) | Live revision, test count, CI gates, production dev path | Updated to live revision `00024-2n2`, `381` tests, current spec `v4.8.17`; production development links moved to the Python runtime/contracts; hybrid policy, research-brief freshness, and deployment caveat added. | README top section; deployment/status links point to `docs/CURRENT_STATUS.md`. |
| `docs/CURRENT_STATUS.md` | Live revision, service inventory, schedules, completion state | Updated waterfall to `00024-2n2`, Search Silo to `00047-gzj`; added supporting manifest services/jobs; added the three 15-minute schedules; recorded the billing-blocked deployment and current verification counts. | `docs/CURRENT_STATUS.md` header, deployment block, schedule block. |
| `docs/tasks/REVIEW_2026-12-28_waterfall-and-search-silo.md` | Verification counts, spec version, W10/W14 status, scheduler claim | Updated verification counts to `372` waterfall / `191` contract tests; current spec `v4.8.17`; W10 marked hybrid; W14 decided advisory; corrected the paid-probe scheduler claim; added a final verification section and deployment blocker. | Review status tables, W10/W14 rows, scheduler bullet, final verification section. |
| `waterfall-content-os/waterfall-content-os/infra/gcp/ENTERPRISE_WATERFALL_V2_GCLOUD_ARCH.md` | Live revision, build ID, test count, prompt-approval framing | Updated live revision, removed the stale build ID, `372` tests, five-agent flow marked advisory; added hybrid contract enforcement and current deployment status. | GCP architecture resource table, CI gate section, sections 3/5. |
| `search-silo/docs/PIPELINE_INTEGRATION.md` | Brief identity, gating semantics, field mapping, pre-publish exception, database model | Rewritten for v4.8: one brief per keyword including no-SERP briefs, row/keyword/site validation, hybrid required-read gating, current brief→column map, documented `ALLOW_PRE_PUBLISH_NO_GSC` exception, Postgres `site_domain` scoping. | Integration doc current content. |
| `waterfall-contracts/README.md` | Validator/apply/test commands | Commands now use `full_enterprise_waterfall_v4_8_audit_clean.json`; package-local test command works. | Command run from `waterfall-contracts`; 60 passed, 0 failed. |
| `waterfall-contracts/CONTRACT_FORMAT.md` | File layout and rule enforcement claims | Removed nonexistent `spec/columns_<stage>.json` reference; clarified rules 1–7, 9–11 are mechanically enforced and rule 8 is a semantic review obligation; added hybrid-runtime note. | Document headings and rule explanation. |
| `docs/tasks/CLAUDE_CONTRACTS_HANDOFF.md` | Port status, stale v4.7 references, known limits, required result section | Added the 2026-12-29 owner decision, current spec paths, updated known limits, and an **Antigravity result** section with validator/test results and explicit remaining work. | Handoff result section. |
| `waterfall-content-os/.../data/imports/enterprise_v2/README.md` | Counts, rules, templates, field families, rebuild guidance | Updated to `236` total / `60` active / `176` retired, `28` rules (`22` active), current spec/contract/verification commands, current TTS/model routing note, and a warning not to overwrite production overlays from the legacy builder. | Data README current content. |
| `waterfall-content-os/.../data/imports/enterprise_v2/media_voice_studio/README.md` | L5 dependencies, model routing, TTS provider, schema/worked-example claim | Dependency table and model tier references updated to the current field library/routing config; Fish Audio (`s2.1-pro` / `drama-3`) recorded as the current TTS route; stale ElevenLabs parameter material marked historical. | Media README top note and field table. |
| `waterfall-content-os/.../data/imports/enterprise_v2/content_blueprints/**` | 231-field blueprint set vs current 60-column runtime | Entire 5-document set marked **legacy/superseded**; counts and retired IDs are no longer presented as current. | Blueprint banners. |
| 14 legacy Node/TS app docs under `waterfall-content-os/waterfall-content-os/docs/` | Legacy 192-field scaffold presented as current | Banners added to all 14; generator now emits the banner; generated-library test asserts it. README legacy section now gathers the old references. | Banner text in all 14; `generated-library.test.mjs` passes 6/6. |

## Code and verification

| Check | Result |
|---|---|
| `python -m pytest waterfall-content-os/waterfall-content-os/tests -q` | **398 passed** (2026-12-29T23:31Z, after TASK-128) |
| `python -m unittest discover -s tests` (from `waterfall-contracts`) | **191 tests, OK (1 skipped)** |
| `waterfall-contracts/scripts/validate_contracts.py` against `full_enterprise_waterfall_v4_8_audit_clean.json` | **60 passed, 0 failed** |
| `scripts/claude_validate_waterfall_spec.py full_enterprise_waterfall_v4_8_audit_clean.json` | **27 passed, 0 failed** |
| `scripts/patch_and_validate_waterfall_v4_8_17_spec.py --check-only` | **0 pending, 0 errors** on all four specs (TASK-126 / TASK-128 re-checks) |
| `tests/test_release_bundle_integrity.py` | **7 passed** (origin/placeholder, duplicate target URLs, lastmod, graph/metadata alignment) |
| `tests/test_public_origin_integrity.py` | **10 passed** (missing/placeholder/invalid origin omission, valid-origin round-trip, L6-502/902/903, CMS JSON-LD, HTML audit) |
| `scripts/load_enterprise_v2_to_pg.py --dry-run` | **303 UPSERTs**; 60 active columns; 4 templates |
| `node --test tests/generated-library.test.mjs` | **6 passed** (including legacy-banner assertion) |
| `python -m unittest discover -s tests` (Search Silo) | **702 tests OK** in 78.771s (2026-12-30T00:58Z, TASK-133; replaces the earlier 678-discovered run with one host-network abort) |
| Hybrid runtime tests | Added brief identity, contract external-read gating, false-completeness gating, GSC-allowance, and `raw_brief` fallback coverage in `test_research_brief_and_direct_llm.py`; added R11 validator coverage in `waterfall-contracts/tests/test_validate_contracts.py`. |

### Code implemented for the hybrid runtime

- `run_enterprise_waterfall_7stage.py` loads the production spec contracts and enforces required external `research_brief` / `user_input` reads in live stages.
- A brief for another keyword or site is rejected before research.
- Required `data_completeness` flags set to `false` gate the column; the documented pre-publish no-GSC allowance makes only the two GSC-owned L2-901 reads optional.
- A structured `raw_brief` fallback is supplied for L1-000 when the API/multi-column intake does not include an Excel first-column blob.
- The rich field-library prompt path and the Langfuse evolved-prompt path are unchanged.
- Five-agent approval remains advisory.

## Remaining limits / blockers

1. **Deployment blocked externally:** Cloud Build source upload returned `403` because the GCP billing account for `leadenrich-a2b9d` was reported delinquent. Re-check at 23:08 UTC: project `billingEnabled: true` but billing account `015094-392C87-F3FF6E` is `open=False`; Cloud Scheduler returns `BILLING_DISABLED`, and authenticated runner `GET /health` last returned HTTP `500`. Live revision `00024` does not include the hybrid runtime, freshness, or release-bundle-integrity source; the documented current tree passes 388 waterfall tests and 191 contract tests but has not been deployed.

## TASK-123 verification-drift closure (2026-12-29T22:14Z)

| Check / change | Result |
|---|---|
| `scripts/export_langflow_v2_5model_council_flow.py` | Re-exported at architecture `4.8.17` / contract `2026.12-v4.8.17`; embedded 60-field catalog matches `field_library_v2.json` (L4-910, L5-913, L6-502 included). New parity test covers IDs, names, levels, `depends_on`, schemas, prompts, and `system_instruction`. |
| Left-to-right audit | `waterfall_v2_cloudrun_server.py` now checks actual active-column indices and reports `strict_left_to_right_violations`; `L6-901` is ordered before `L6-502` across the field library, production specs, 235-column alias bundle, Excel intake spec/CSV, 5-agent approval manifest, and `waterfall-contracts/contracts/L6.json` (Excel `L6-901` = AZ, `L6-502` = BA). Regression coverage added. |
| Hybrid prompt-layer split | Documented in the runtime README and `waterfall-contracts/CONTRACT_FORMAT.md`: `field_library_v2.json` is the runtime prompt source; the production spec is the `input_contract`/`output_contract` gating layer. New test asserts the layers remain distinct and the rich library prompt still renders. No prompt equalization or strict contract-shaped migration was performed. |
| Benchmark / provenance | All spec manifests label the benchmark Phase 1 text-only (`46/46 = 60 active minus 14 L5 media columns`, not 60/60) and mark the E2E artifact as not persisted (`live_artifact_persisted: false`); release manifests now agree on live revision `seo-waterfall-v2-runner-00024-2n2` (100% traffic, verified with `gcloud`). `data/reports/README.md` records that `five_model_council_selfcheck_report.json` is `dry_run: true` and not live-run evidence. |
| Remaining blockers | Real E2E artifact persistence requires an authorised paid live run (not authorised this cycle). Deployment remains blocked by the closed billing account / `BILLING_DISABLED`; live state was not altered. |
2. **Strict contract-shaped prompt/output migration is deferred by the owner's hybrid decision.** Upstream rich field-property required reads are still governed by the existing dependency, research, evidence, and validation gates rather than a full contract read map; exact contract `output_schema` validation is not applied to the richer production field outputs. The contract harness and contract tests remain structurally complete.
3. **External business inputs still required:** first-party evidence, Search Console property access, a publicly reachable site for `ai_access`, human review approval, and the unhealthy provider credentials/budgets remain outstanding. These are outside documentation compliance.
4. **Search Silo full suite:** the current local run passes **702 tests OK** (TASK-133, 2026-12-30T00:58Z); the earlier host-network connection error was not reproduced.
5. **Legacy content blueprints:** marked legacy rather than rewritten to the 60-column architecture. The production field library, templates, contracts, and current spec are the authoritative sources.
6. **Live-only snapshots not re-probed in this pass:** specific build IDs, the 8/14 provider-health snapshot, the `seo-geo-framework` 19/19 smoke result, and individual run timings/scores are historical until the billing block is cleared and they are re-probed. No repository-committed artifact currently reproduces those live claims.

## TASK-124 research-brief freshness closure (2026-12-29T22:56Z)

| Check / change | Result |
|---|---|
| Brief freshness provenance | `run_enterprise_waterfall_7stage.py` parses `research_brief.generated_at` (ISO-8601 UTC) and reports `FRESH` / `STALE` / `UNKNOWN` / `FUTURE` with a default 30-day limit through both `research_brief_meta.freshness` and `run_pipeline.research_brief_freshness`. |
| Stale-brief gate | Research-gated columns return `INSUFFICIENT_DATA: research_brief stale: ...` via the existing research gate when a parseable timestamp exceeds `WATERFALL_RESEARCH_BRIEF_MAX_AGE_DAYS` (default 30). Missing/malformed timestamps remain `UNKNOWN` and non-blocking; `WATERFALL_ALLOW_STALE_RESEARCH_BRIEF=true` is the explicit bypass while metadata stays factual. |
| L1-902 brief-date grounding | The deterministic update-window tag uses `research_brief.generated_at` when present and falls back to runtime `analysis_date`. Its `analysis_date` reflects the chosen date and its keys remain within the production L1-902 output schema; the source and brief timestamp are stored on pipeline state and exposed as `run_pipeline` `google_update_window_provenance`. Prompt layers, evolved-prompt consumption, the 60 columns, and contracts are unchanged. |
| Tests | New `tests/test_research_brief_freshness.py` **7 passed**; full waterfall suite **381 passed**; contract suite **191 tests OK (1 skipped)**; contract validator **60/0**; independent spec validator **27/0**; all four production specs `--check-only` **0 pending / 0 errors**; focused TASK-124/brief/gate suites **34 passed**. |
| Deployment / live revision | Not deployed: at 22:30 UTC the project reported `billingEnabled: true` but linked account `015094-392C87-F3FF6E` remained `open=False`; live revision remains `seo-waterfall-v2-runner-00024-2n2` (100% traffic). The deployable tree therefore lacks the freshness/L1-902 changes until the account owner restores billing. |

## TASK-126 release-bundle integrity closure (2026-12-29T23:12Z)

| Check / change | Result |
|---|---|
| Site origin guard | `POST /v2/compile-site-cluster` and `/v2/compile-release-bundle` require an absolute `http`/`https` `base_url` with a host; placeholder hosts (`example.com`/`example.org`/`example.net` and subdomains), credentials, queries, fragments, and whitespace return `400`. `robots.txt` no longer falls back to `example.com`. |
| Duplicate target URLs | Page slugs use the same 72-character normalization as the cross-row link graph; duplicate normalized slugs (including collisions after truncation) return `400` with `{slug, page_indexes}` rather than silently emitting an invented `-2` URL and overwriting page metadata. Non-dict pages are rejected; graph nodes and page metadata are verified by row index. |
| Sitemap lastmod provenance | Optional per-page `lastmod` / `last_modified` / `updated_at` (ISO-8601 date or datetime) is the only source of `<lastmod>`; absent dates omit the tag, malformed dates return `400`, and the compile date is never fabricated. |
| Endpoint schemas | `scripts/export_full_v3_spec_json.py` requires `base_url` (absolute-URL pattern) and documents optional page `lastmod`; all production specs were regenerated and pass the v4.8.17 patcher. |
| Tests | New `tests/test_release_bundle_integrity.py` **7 passed**; targeted new + existing site-cluster/release tests **12 passed**; full waterfall pytest **388 passed**; contract suite **191 tests OK (1 skipped)**; contract validator **60 passed / 0 failed**; independent spec validator **27 passed / 0 failed**; patcher apply and check-only **0 changes / 0 pending / 0 errors** on four specs. |
| Deployment / live revision | Not deployed: re-check at 23:08 UTC shows project `billingEnabled: true` but linked account `015094-392C87-F3FF6E` `open=False`; live revision remains `seo-waterfall-v2-runner-00024-2n2` (100% traffic), which predates this change. |

## TASK-128 public-origin integrity closure (2026-12-29T23:31Z)

| Check / change | Result |
|---|---|
| Deliverable canonical origin | `assemble_masterpiece_deliverable._build_document` validates `site_base_url` / `L1-007` / `SITE_BASE_URL`; only absolute public `http`/`https` origins without credentials, query, fragment or whitespace and without RFC 2606 `example.com`/`example.org`/`example.net` hosts (or subdomains) are accepted. Missing, invalid or placeholder origins omit `canonical` / `og:url` (Markdown frontmatter becomes `canonical_url: ""`) and add an explicit warning; `https://example.com` is never substituted. |
| Supplied canonical & JSON-LD | A supplied placeholder/invalid `canonical_url` is dropped; `build_json_ld` omits `@id`/`url` when no canonical exists; `compile_multi_cms_import_pack` no longer falls back to `https://example.com/{slug}`. Valid origins still round-trip to the canonical tag, OG URL, JSON-LD and summary. |
| Pre-publish gate audit | `audit_rendered_html_seo` now records `canonical_url` and `canonical_url_problem` and fails `passed` for placeholder/malformed canonicals in addition to missing canonicals. |
| Publish manifest & summaries | L6-502 emits empty `canonical_url` / `og:url` with an explanatory summary when no valid origin exists; L6-902/L6-903 summaries say `site origin unavailable` instead of inserting `https://example.com`. Publish-status semantics, the L1-007 dry-run scaffold and all contract/spec files are unchanged. |
| Tests | New `tests/test_public_origin_integrity.py` **10 passed**; full waterfall pytest **398 passed**; contract suite **191 tests OK (1 skipped)**; contract validator **60 passed / 0 failed**; independent spec validator **27 passed / 0 failed**; patcher check-only **0 pending / 0 errors**. Existing gate-approval fixtures that used `example.com` canonicals now compile with valid `proof.*.example` origins. |
| Deployment / live revision | Not deployed: re-check at 23:30 UTC shows project `billingEnabled: true` but linked account `015094-392C87-F3FF6E` `open=False`; live revision remains `seo-waterfall-v2-runner-00024-2n2` (100% traffic). Next action: restore billing, deploy the verified tree, and verify the new revision. |

## TASK-133 Search Silo silo-map origin integrity closure (2026-12-30T00:58Z)

| Check / change | Result |
|---|---|
| Gap reproduced | Probe of `silo_mapper.build_silo_map(services=["Roofing"], own_domain="", ...)` emitted `jsonld_templates` containing `https://example.com` (13 occurrences) and, with a store, `geo_2027_audit.own_domain == "example.com"` (14 occurrences). `POST /silo/map` accepts a blank/omitted `own_domain` with HTTP `200`, and `POST /silo/generate-page` stores the template JSON-LD verbatim. |
| Origin guard | `silo_mapper._origin_domain` returns `""` for blank hosts and RFC 2606 `example.com`/`example.org`/`example.net` hosts (plus subdomains). |
| JSON-LD templates | `_schema_jsonld_templates` emits Organization `@id`/`url`, Service `@id`/`url`/`provider`, Offer `itemOffered.url`, author `worksFor`, and Breadcrumb `item` values only when a publishable origin exists; otherwise they are omitted, never replaced with a placeholder host. Real domains keep the previous absolute URLs. |
| GEO audit / warnings | `build_silo_map` uses the publishable origin for templates, live-enrichment `site_domain`, and `geo_2027_brief`; without an origin it keeps `geo_2027_audit: null`, sets `site.own_domain: null`, and adds a top-level `warnings` list. |
| Tests | `search-silo/tests/test_silo_mapper.py` **8 tests OK** (4 new); full Search Silo suite **702 tests OK** in 78.771s; full waterfall pytest **398 passed**; contract suite **191 tests OK (1 skipped)**; contract validator **60 passed / 0 failed**; spec validator **27 passed / 0 failed**; patcher check-only **0 pending / 0 errors** on four specs. |
| Deployment / live revision | Not deployed (read-only re-check 00:59 UTC): project `billingEnabled: true` but linked account `015094-392C87-F3FF6E` `open=False`; `search-silo-api` remains `search-silo-api-00049-zlg` and `seo-waterfall-v2-runner` remains `seo-waterfall-v2-runner-00024-2n2` at 100% traffic. Next action: restore billing, deploy the verified tree, verify the new revisions, and re-check `POST /silo/map` without `own_domain` (expect `warnings`, no placeholder origin). |
