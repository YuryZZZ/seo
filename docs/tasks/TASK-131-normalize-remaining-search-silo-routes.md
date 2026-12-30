# TASK-131: Normalize Remaining Search Silo API Route Inputs & Harden Malformed Payloads

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T00:25:00Z
- **Skill**: orchestrator-loop

## Goal
Complete residual input normalization (`own_domain`, `country`, `language`, `keyword`, `engines`, `slug`/`title`/`service`) and malformed-store/payload hardening across the remaining `search-silo/search_silo/api.py` routes that were not covered by TASK-130, without altering the existing `/site-audit`, `/audit`, `/ai-ready` URL handling or `POST /volumes` keyword list semantics.

## Gap found
1. Routes outside TASK-130's scope (`GET /serp`, `POST /research`, `GET /report`, `/report.html`, `/trends`, `/brief`, `POST /briefs`, `POST /import/gsc`, `POST /import/bing`, `POST /volumes`, `POST /serp-features`, `POST /backlinks`, `POST /ai/citations`, `GET /ai/report`, `GET /geo/2027`, `POST /silo/map`, `GET /silo/site/{own_domain}/content-pack` & `/developments` & `/pages`, `POST /silo/generate-page`, `POST /silo/chat`) accepted padded/mixed-case/blank `own_domain`, `country`, `language`, `keyword`, engine lists, and `slug`/`title`/`service` values, or failed to reject invalid domains with HTTP `422` before touching stores/provider calls.
2. `POST /silo/generate-page` and `POST /silo/chat` assumed stored `latest_map`, `briefs`, `silos`, `jsonld_templates`, and `subtopics` were well-typed dicts/lists and assumed `matched_brief["geo_2027"]` existed, so malformed store payloads could raise `AttributeError`/`TypeError`/`KeyError` and return HTTP `500`.
3. `GET /serp` previously validated `MAX_ENGINES` after normalizing/deduplicating the engine list; duplicate engine names beyond the limit could bypass the bound, and the route did not normalize `q`/`country` or enforce `_require_own_domain` before `save=true` writes.

## Steps
1. Add focused helpers in `search-silo/search_silo/api.py`:
   - `_norm_country(value, default="gb")`, `_norm_lang(value, default="en")`, `_norm_engines(raw)` (strip, lowercase, dedupe, keep non-empty), `_clean_kw(value)` (strip + lowercase).
   - `checked_domain(own_domain)`: strip, reject blank / `> MAX_DOMAIN_CHARS` / `..` / leading `.` or `-` / non-`_HOST_RE.fullmatch` with HTTP `422`; return `domain_of(value)`.
   - Wire `store_for` and `_require_own_domain` through `checked_domain`.
2. Normalize inputs across the remaining routes listed above (`own_domain` via `checked_domain`, `country` via `_norm_country`, `language` via `_norm_lang`, `keyword` via `_clean_kw` with HTTP `422` when blank, engine lists via `_norm_engines` filtered to `ENGINES` where appropriate, dedupe keyword lists while preserving order).
3. In `GET /serp`: validate the raw engine count (`raw_names` from non-blank comma-separated entries, `> MAX_ENGINES` → HTTP `422` `"at most 8 engines"`) BEFORE deduping with `_norm_engines`, normalize `country`, and validate `_require_own_domain` before `save=true` writes.
4. In `POST /silo/generate-page` and `POST /silo/chat`: validate non-empty `own_domain` via `checked_domain`, reject blank `keyword`/`slug`/`title` with HTTP `422`, strip `slug`/`title`/`service`, and defend against malformed store payloads (non-dict `latest_map`/`jsonld_templates`, non-list `briefs`/`silos`/`subtopics`, non-dict entries, missing `geo_2027` falling back to `geo_2027.geo_2027_brief`, case-insensitive service matching, truthy slug/keyword filtering).
5. Add regression tests in `search-silo/tests/test_hydrogen_api_routes.py` (`TestInputNormalizationAndHardening`, 7 methods).

## Non-goals
- No changes to `/site-audit`, `/audit`, `/ai-ready` URL normalization or `POST /volumes` keyword-entry handling.
- No new endpoints, dependencies, or vault/OAuth/provider key changes.
- No billing relink, live deploy, or paid provider probes.
- No unrelated refactors.

## Verification
- Targeted:
  - `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_api.py" -v`
  - `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_hydrogen_api_routes.py" -v`
- Full suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Billing/deploy re-check (read-only `gcloud`).

### Observed Results
- Targeted tests:
  - `test_api.py`: `Ran 13 tests in 1.709s — OK` (confirms `/serp` raw engine bound returns `422` before dedupe).
  - `test_hydrogen_api_routes.py`: `Ran 30 tests in 9.310s — OK` (new `TestInputNormalizationAndHardening` passes across all 7 methods).
- Full Search Silo suite: `Ran 695 tests in 72.977s — OK` (exit code 0).
- Scoped diff: `2 files changed, 655 insertions(+), 81 deletions(-)` (`search-silo/search_silo/api.py`, `search-silo/tests/test_hydrogen_api_routes.py`).
- Read-only billing / Cloud Run re-check (2026-12-30T00:34Z):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False\tlegalai` (`EXIT_BA=0`)
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/015094-392C87-F3FF6E\tTrue` (`EXIT_BP=0`)
  - `gcloud run services describe search-silo-api --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.conditions[0].status,status.conditions[0].message)" --quiet` → `search-silo-api\tsearch-silo-api-00049-zlg\tTrue\t` (`EXIT_CR=0`)
  - **Deployment BLOCKED:** linked billing account `015094-392C87-F3FF6E` is closed (`open=False`); no billing relink, deploy, or paid probe performed. Live revision remains `search-silo-api-00049-zlg`, which predates TASK-131.

## Done Criteria
- [x] Remaining Search Silo API routes normalize `own_domain`, `country`, `language`, `keyword`, engine lists, and reject blank/invalid inputs with HTTP `422`.
- [x] `POST /silo/generate-page` and `POST /silo/chat` tolerate malformed stored payloads without HTTP `500`.
- [x] `GET /serp` enforces `MAX_ENGINES` on raw engine count before dedupe and validates `save=true` domain.
- [x] Targeted and full Search Silo tests pass.
- [ ] Live Cloud Run deployment & live `/health` verification — **BLOCKED** by closed GCP billing account `015094-392C87-F3FF6E` (`open=False`); live revision remains `search-silo-api-00049-zlg`.
