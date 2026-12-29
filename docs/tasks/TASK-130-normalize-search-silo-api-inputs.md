# TASK-130: Normalize Search Silo API Inputs

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-29T23:44:00Z
- **Skill**: orchestrator-loop

## Goal
Normalize Search Silo API inputs across budget, silo-map, content-pack, and developments routes so padded, mixed-case, or blank `site_domain`, `provider`, `own_domain`, and `country` values cannot bypass validation or break exact-match lookups.

## Gap found
1. `POST /silo/budgets` (`silo_set_budget` in `search-silo/search_silo/api.py`) passed `req.provider` and `req.site_domain` unnormalized into `store_for`/vault store and `set_daily_budget_cap`, allowing padded/uppercase provider keys (e.g., `"  BRAVE "`) and padded domains (e.g., `" acme.example "`) to be persisted separately, and allowing a whitespace-only `provider` to bypass the minimum-length check.
2. `POST /silo/map` (`create_silo_map`) passed `req.own_domain` directly to `silo_mapper.build_silo_map`, `store.save_silo_map`, and Langfuse trace metadata without calling `checked_domain`; blank or whitespace-padded domains produced empty/padded domain keys instead of matching the vault store's normalized domain or `"default"` fallback.
3. `GET /silo/site/{own_domain}/content-pack` and `GET /silo/site/{own_domain}/developments` passed the `country` query parameter verbatim into brief filtering, competitor leaderboard filtering, and trace metadata, so `""`, `"   "`, `"GB"`, or `" gb "` failed exact matches against lowercase brief countries and stored SERP country snapshots.

## Steps
1. In `search-silo/search_silo/api.py` (`silo_set_budget`), strip and validate `site_domain` via `checked_domain` when non-empty (`""` when blank), normalize `provider = req.provider.strip().lower()`, and raise `HTTPException(422, "provider is required")` when the normalized provider has fewer than 2 characters.
2. In `search-silo/search_silo/api.py` (`create_silo_map`), strip and validate `own_domain` via `checked_domain` when non-empty, using the normalized domain for `store_for`/`_vault_store`, `silo_mapper.build_silo_map`, `store.save_silo_map` (blank → `"default"`), and the Langfuse trace input.
3. In `search-silo/search_silo/api.py` (`site_content_pack` and `site_developments`), normalize `country = (country or "").strip().lower() or None` before brief filtering, `competitors.leaderboard(...)`, and trace metadata.
4. Add regression tests:
   - `search-silo/tests/test_studio_preload_and_developments.py`: `test_content_pack_and_developments_normalize_country_query` covering `None`, `""`, `"   "`, `"GB"`, `" gb "`, and `"us"` across both endpoints.
   - `search-silo/tests/test_hydrogen_api_routes.py`: extend `test_silo_budgets_validation_and_isolation` with whitespace-only provider (`422`) and padded/mixed-case provider/domain normalization (`200` with `"brave"` / `"acme.example"`).
   - `search-silo/tests/test_silo_mapper.py`: extend `test_api_studio_ui_and_silo_endpoints` with blank and padded `own_domain` `POST /silo/map` requests verifying `"default"` and `"padded.example"` persisted without whitespace.

## Non-goals
- No new endpoints, dependencies, or changes to vault/oauth/provider keys.
- No billing relink, live deploy, or paid provider probes.
- No unrelated refactors.

## Verification
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_studio_preload_and_developments.py" -v`
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_hydrogen_api_routes.py" -v`
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_silo_mapper.py" -v`
- Full suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Billing/deploy re-check (read-only `gcloud`).

### Observed Results
- Targeted tests:
  - `test_studio_preload_and_developments.py`: `Ran 14 tests in 1.389s — OK` (new `test_content_pack_and_developments_normalize_country_query` passes).
  - `test_hydrogen_api_routes.py`: `Ran 23 tests in 16.927s — OK` (updated `test_silo_budgets_validation_and_isolation` passes).
  - `test_silo_mapper.py`: `Ran 4 tests in 0.988s — OK` (updated `test_api_studio_ui_and_silo_endpoints` passes).
- Full Search Silo suite: `Ran 688 tests in 83.083s — OK` (`EXIT_FULL=0`).
- Scoped diff: `4 files changed, 164 insertions(+), 6 deletions(-)` (`search-silo/search_silo/api.py`, `search-silo/tests/test_hydrogen_api_routes.py`, `search-silo/tests/test_silo_mapper.py`, `search-silo/tests/test_studio_preload_and_developments.py`).
- Read-only billing / Cloud Run re-check (2026-12-29T23:46Z):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False\tlegalai` (`EXIT_BA=0`)
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/015094-392C87-F3FF6E\tTrue` (`EXIT_BP=0`)
  - `gcloud run services describe search-silo-api --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.conditions[0].status,status.conditions[0].message)" --quiet` → `search-silo-api\tsearch-silo-api-00049-zlg\tTrue\t` (`EXIT_CR=0`)
  - **Deployment BLOCKED:** linked billing account `015094-392C87-F3FF6E` is closed (`open=False`); no billing relink, deploy, or paid probe performed. Live revision remains `search-silo-api-00049-zlg`, which predates TASK-130.

## Done Criteria
- [x] `POST /silo/budgets` normalizes `provider` and `site_domain` and returns HTTP `422` for blank/too-short provider.
- [x] `POST /silo/map` normalizes `own_domain` via `checked_domain` and stores blank as `"default"`.
- [x] `GET /silo/site/{own_domain}/content-pack` and `/developments` normalize `country`.
- [x] Targeted and full Search Silo tests pass.
- [ ] Live Cloud Run deployment & live `/health` verification — **BLOCKED** by closed GCP billing account `015094-392C87-F3FF6E` (`open=False`); live revision remains `search-silo-api-00049-zlg`.
