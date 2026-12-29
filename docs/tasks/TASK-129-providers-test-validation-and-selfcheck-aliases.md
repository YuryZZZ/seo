# TASK-129: Validate /silo/providers/test Input and Fix Selfcheck UI Aliases

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-29T23:28:00Z
- **Skill**: orchestrator-loop

## Goal
Harden `POST /silo/providers/test` input handling so provider names are normalized and unknown names return a sanitized HTTP `422` instead of an unhandled HTTP `500`, and fix Search Silo Studio's selfcheck badge alias mapping for `google_ads_keyword_planner`, `dataforseo_keywords`, and `serpapi_features`.

## Gap found
1. `silo_test_providers` in `search-silo/search_silo/api.py` filters `req.only` only by exact match against `_RETIRED_ATTRS`, without trimming or lowercasing. Uppercase or padded names (e.g., `"DDG"`, `" DDG "`) or unknown names (e.g., `"nosuch"`, `["ddg", "bogus"]`) reach `selfcheck._select`, which raises `ValueError("unknown provider(s): ...")`; the endpoint does not catch it, producing an unhandled HTTP `500`.
2. `SELFCHECK_KEY_ALIASES` in `search-silo/search_silo/web/studio.html` is missing aliases for three existing selfcheck keys:
   - `google_ads_keyword_planner` → should map to `ads_keywords` (currently rendered as `—`).
   - `dataforseo_keywords` → should map to `dfs_keywords` (currently rendered as `—`).
   - `serpapi_features` → currently falls through to `serpapi` via the `name.includes(k)` fallback, showing the wrong check badge instead of `features` (the `serpapi_features` check in `selfcheck.py`).

## Steps
1. In `search-silo/search_silo/api.py` (`silo_test_providers`), normalize each `req.only` entry with `raw.strip().lower()`, skip empty and retired names, and wrap `selfcheck.run_checks(...)` in `try/except ValueError` raising `HTTPException(422, _sanitize_error_text(str(exc)))`.
2. In `search-silo/search_silo/web/studio.html` (`SELFCHECK_KEY_ALIASES`), add `["ads_keywords", "google_ads_keyword_planner"]`, `["dfs_keywords", "dataforseo_keywords"]`, and `["features", "serpapi_features"]`, preserving all existing pairs.
3. Add regression tests:
   - `search-silo/tests/test_hydrogen_api_routes.py`: `test_silo_providers_test_validates_and_normalizes_only` covering padded/mixed-case normalization, `422` on unknown names with zero outbound calls, and `200` empty results for `[]`, blank, and retired-only selections.
   - `search-silo/tests/test_studio_preload_and_developments.py`: extend `test_selfcheck_aliases_and_checkkey_badge_mapping` with the three new pairs and Node assertions for `google_ads_keyword_planner`, `dataforseo_keywords`, `serpapi_features`, and `serpapi`.

## Non-goals
- No change to `selfcheck.py` `_select` `ValueError` contract or `CHECK_NAMES`.
- No fabricated `keywords_everywhere` selfcheck key (no backend check exists for it yet; Studio still shows `—`).
- No change to endpoint URLs, provider credentials/vault, or dependencies.
- No billing relink, live deploy spend, or paid provider probes.

## Verification
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_hydrogen_api_routes.py" -v`
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_studio_preload_and_developments.py" -v`
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_selfcheck.py" -v`
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_studio_ui.py" -v`
- Full suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Billing/deploy re-check (read-only `gcloud`).

### Observed Results
- Targeted tests:
  - `test_hydrogen_api_routes.py`: `Ran 23 tests in 7.560s — OK` (new `test_silo_providers_test_validates_and_normalizes_only` passes).
  - `test_studio_preload_and_developments.py`: `Ran 13 tests in 0.955s — OK` (Node alias mapping check passes).
  - `test_selfcheck.py`: `Ran 22 tests in 0.019s — OK`.
  - `test_studio_ui.py`: `Ran 5 tests in 0.225s — OK`.
- Full Search Silo suite: `Ran 687 tests in 65.802s — OK` (`EXIT_FULL=0`).
- Scoped diff: `4 files changed, 69 insertions(+), 4 deletions(-)` (`search-silo/search_silo/api.py`, `search-silo/search_silo/web/studio.html`, `search-silo/tests/test_hydrogen_api_routes.py`, `search-silo/tests/test_studio_preload_and_developments.py`).
- Read-only billing / Cloud Run re-check (2026-12-29T23:28Z):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False	legalai` (`EXIT_BA=0`)
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/015094-392C87-F3FF6E	True` (`EXIT_BP=0`)
  - `gcloud run services describe search-silo-api --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.conditions[0].status,status.conditions[0].message)" --quiet` → `search-silo-api	search-silo-api-00049-zlg	True	` (`EXIT_CR=0`)
  - **Deployment BLOCKED:** linked billing account `015094-392C87-F3FF6E` is closed (`open=False`); no billing relink, deploy, or paid probe performed. Live revision remains `search-silo-api-00049-zlg`, which predates TASK-129.

## Done Criteria
- [x] `POST /silo/providers/test` normalizes `only` entries (`strip().lower()`), skips empty/retired names, and returns sanitized HTTP `422` on unknown names before any outbound check runs.
- [x] `SELFCHECK_KEY_ALIASES` in `studio.html` maps `google_ads_keyword_planner` → `ads_keywords`, `dataforseo_keywords` → `dfs_keywords`, and `serpapi_features` → `features`.
- [x] Targeted and full Search Silo tests pass.
- [ ] Live Cloud Run deployment & live `/health` verification — **BLOCKED** by closed GCP billing account `015094-392C87-F3FF6E` (`open=False`); live revision remains `search-silo-api-00049-zlg`.
