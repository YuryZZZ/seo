# Feeding the content pipeline from search-silo

Purpose: replace research that a language model writes from nothing with measured data.
The silo is the single source of truth for search data; the content pipeline only reads it.

## Contract

1. Run the silo for a site (`python -m search_silo.jobs --config sites.json`).
2. It writes one JSON brief per keyword to `<briefs_dir>/<domain>/<keyword-slug>.json`
   and an `index.json` listing every brief with its `data_completeness` flags.
   A keyword with no successful SERP snapshot still gets a brief (`serp: false`, with
   the reason in `missing_data`); it is counted in `skipped_no_serp` and is never
   counted as complete.
3. The content pipeline validates the brief's `keyword` and `own_domain` against the
   row before research runs. A brief for another keyword or site is rejected rather
   than silently reused.
4. A column may use only the research data its production contract declares. The
   production runtime (hybrid v4.8, 2026-12-29) enforces required `research_brief` and
   `user_input` reads before a model-calling stage: an absent/empty required read, a
   required `data_completeness` flag set to `false`, or an upstream insufficient-input
   value gates the column with `INSUFFICIENT_INPUT`/`INSUFFICIENT_DATA` and calls no model.
   Optional brief reads do not stop the column. `missing_data` is read by several
   columns to inspect what was not collected; it is not a blanket gate on every item.
   This hybrid rule supersedes the older "any `missing_data` item stops the column"
   wording. Upstream row reads remain governed by the existing dependency, research,
   evidence, and validation gates until the contract-shaped prompt migration is done.

## Field mapping (enterprise waterfall v4.8 column IDs)

`*` marks a read that the production contract marks required. The production contracts
live in `waterfall-contracts/contracts` and are embedded in
`full_enterprise_waterfall_v4_8_audit_clean.json`. This table is the current read map,
not the historical v3.8 mapping.

| Brief field | Feeds column | Use |
|---|---|---|
| `serp.engines.*` (ranking URLs, titles) | `L2-101`*, `L2-901`, `L2-902` | Search results composition and intent evidence |
| `serp.people_also_ask` | `L2-101`, `L2-102`, `L2-902` | Real sub-questions for intent, gap, and fan-out checks |
| `serp.related_searches` | `L2-902` | Related-query fan-out coverage |
| `competitors[]` | `L2-102`*, `L2-903`* | Who ranks; replaces model-guessed competitors |
| `benchmark` | `L2-904`*, `L3-901` | Measured page benchmarks (floor, not a recipe) |
| `gaps[]` | `L2-102` | Missing coverage relative to ranking pages |
| `own.search_console`, `own.ai_feature_clicks` | `L2-901` | Clicks, impressions, average position, AI-feature clicks |
| `own.ranking_url` | `L4-910` | Existing ranking URL fallback for the entity graph |
| `ai_citations` | `L2-901`* | Which engines cite the site and which domains are cited instead |
| `data_completeness.owned_metrics`, `data_completeness.ai_citations` | `L2-901`* | Required collection flags for the metrics above |
| `keyword` | `L3-901`*, `L3-904`*, `L4-901`* | Row keyword cross-check and research grounding |
| `country` | `L2-903` | Market scope |
| `generated_at` | `L1-902` | Freshness catalogue input |
| `missing_data` | `L2-101`, `L2-102`, `L2-901`, `L2-902`, `L2-903`, `L2-904`, `L3-901`, `L4-901` | Inspect what was not collected; optional reads |

`own.positions` and `benchmark.common_schema_types` are present in some briefs but are
not read by any current production column. `ai_citations` is read by `L2-901` only, not
by `L2-902` or `L7-612`; `gaps` is read by `L2-102` only; `data_completeness` is read by
`L2-901` only.

## Rules for the pipeline side

- Add `research_brief_path` and `research_brief_sha256` to each row so every output can be
  traced to the data it was built from.
- `L2-901` must not describe Search Console data it was never given. Without an allowed
  pre-publish posture, its required GSC/AI-citation reads gate the column. The documented
  `ALLOW_PRE_PUBLISH_NO_GSC` exception makes only the two GSC-owned reads optional
  (`own.search_console` and `data_completeness.owned_metrics`); the column must then
  explicitly mark those metrics as unavailable and never estimate them.
- `L4-904` (proof, cases, numbers) is NOT fed by the silo. The silo holds search data, not the
  business's own evidence. That column still needs a first-party evidence input.
- Benchmarks describe pages that rank. Treat them as a floor to check against, not a recipe.
- A brief is scoped to one site (`site_domain`) and keyword. The SQLite job runner can keep
  one database file per site; the Postgres deployment uses one shared DSN and scopes rows by
  `site_domain`.

## Live Cloud Run API & Handoff Integration (`redbuilt-websites`)

Search Silo is also deployed as a live Cloud Run service in GCP project `redbuilt-websites`, backed by Cloud SQL PostgreSQL (`search_silo`):

- **Base URL**: `https://search-silo-api-236059093063.europe-west2.run.app`
- **GZip compression**: `app.add_middleware(GZipMiddleware, minimum_size=1024)` is enabled on the FastAPI app so large responses (such as the 37.9 MB `/silo/site/{own_domain}/content-pack` payload) are compressed over the wire when `Accept-Encoding: gzip` is sent.
- **Read-only Handoff & DB Run Audit Endpoints**:
  - `GET /silo/site/{own_domain}/handoff-map` (optional `?country=...`): returns the ordered `HANDOFF.md` export summary map (`pages`, `counts`, `handoff_problems`) for all stored briefs of a site.
  - `GET /silo/site/{own_domain}/handoff-pages/{page_id}` (optional `?country=...`): returns the single-page `HANDOFF.md` case payload (`_meta`, `user_input`, `research_brief`), preserving `user_input.first_party_evidence` verbatim.
  - `GET /silo/site/{own_domain}/handoff-bundle.zip` (optional `?country=...`): returns the 1-file ZIP archive (`content_map.json` + all `page-*.json` files), matching CLI `python -m search_silo export-handoff --own-domain <DOMAIN> --zip <PATH.zip>` (alongside `--out <DIR>`).
  - `GET /silo/runs` (optional `?own_domain=...&limit=50`): lists recorded search, audit, and pipeline runs stored in Cloud SQL (`job_runs`).
- **End-to-End 1-File ZIP Handoff Workflow (Search Silo -> Waterfall)**:
  - **Search Silo -> Waterfall Proxy**: Search Silo exposes `GET /silo/site/{own_domain}/handoff-bundle.zip` (or CLI `python -m search_silo export-handoff --own-domain <DOMAIN> --zip <PATH.zip>`), and both Local and Cloud Run Waterfall servers expose `GET /v2/handoff/bundle.zip`.
  - **Waterfall Studio**: In Waterfall Studio, the **Download All (ZIP)** button (`#btn_download_handoff_zip`) downloads the full ZIP bundle directly via `/v2/handoff/bundle.zip`.
  - **1-Command Offline Pipeline**: Run `python scripts/local_run_offline_pipeline.py --handoff-zip <PATH.zip> [--handoff-page-id <SLUG>]` or `Start-LocalSEOStack.ps1 -Mode Pipeline -HandoffZip <PATH.zip> [-HandoffPageId <SLUG>]`.
- **Search Silo Studio (`HANDOFF Export & DB Runs` tab)**: In `search_silo/web/studio.html`, the `HANDOFF Export & DB Runs` tab (`data-view="handoff"`) loads `/silo/site/{own_domain}/handoff-map`, filters pages by priority or search text, downloads per-page `page-{page_id}.json` payloads from `/silo/site/{own_domain}/handoff-pages/{page_id}`, provides **"Download All (ZIP)"** (`GET /silo/site/{own_domain}/handoff-bundle.zip`), and inspects the Cloud SQL DB runs audit log via `/silo/runs`.
- **Downstream Handoff Consumer & Cloud Validation**:
  - `waterfall-content-os/waterfall-content-os/scripts/search_silo_pages.py` (or `scripts/Start-LocalSEOStack.ps1 -Mode Handoff -Project <project> [-PageId <id>] [-Priority high|medium|low] [-DryRun|-Go]`): reads planned pages read-only from `gs://redbuilt-websites-search-silo/briefs/<project>/`, validates the handoff contract, and defaults to `--dry-run` unless `--go` is specified. For read-only GCS ZIP export: `python waterfall-content-os/waterfall-content-os/scripts/search_silo_pages.py export-zip <project> --out <PATH.zip>`.
  - `scripts/validate_cloud_search_silo.py --check-handoff`: validates the live `redbuilt-websites` Cloud Run service (`/health`, GZip-enabled `/content-pack`, `/developments`, live `/audit` & `/serp` DB recording in `/silo/runs`) and verifies `/silo/site/{domain}/handoff-map`, `/silo/site/{domain}/handoff-pages/{first_page_id}`, and `/silo/site/{domain}/handoff-bundle.zip` (`282` archive files = `content_map.json` + `281` `page-*.json` on `costsandcontracts.co.uk`, `0` handoff problems, `user_input.first_party_evidence == []`, non-empty `user_input.raw_brief`, and `research_brief.keyword`).

## Not covered

- Search volumes appear in the HTML report and the `keyword_volumes` table, not yet in the brief.
