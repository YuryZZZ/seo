# TASK-127: Costs & Contracts Developments Payload Resilience

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-29T23:17:00Z
- **Skill**: orchestrator-loop

## Goal
Harden `build_site_developments` (used by `/silo/site/{own_domain}/developments` and `/silo/site/{own_domain}/content-pack`) so malformed or non-numeric database rows never raise unhandled `AttributeError` / `TypeError` / `ValueError` (HTTP 500) for the Costs & Contracts preset site, while preserving identical outputs for valid data.

## Gap found
`build_site_developments` assumes nested DB JSON fields are dicts/lists/ints:
1. `pack` itself is assumed to be a dict (`pack.get(...)`).
2. `silo_map` truthy non-dict (list/str) crashes `.get("summary")` / `.get("silos")` and still reports `has_silo_map: True` via `bool(pack.get("silo_map"))`.
3. `silo_map["summary"]` truthy non-dict crashes `.get(...)` on the summary fields.
4. `content_briefs` non-list (int) crashes iteration.
5. Inside brief loop: `brief`, `geo_2027`, `data_completeness`, and `serp` truthy non-dicts crash `.get(...)`; `missing_data` non-list crashes iteration; `competitors` non-list crashes `len(...)`; `data_completeness` non-dict leaks a non-dict into JSON output.
6. `leaderboard` non-list crashes `[:10]` and `len(...)`.
7. `generated_pages` non-list crashes `len(...)`.
8. `ai_citation_report.engines[*]` fields: `queries`, `own_cited_in`, `queries_cited_in` non-numeric values (`"N/A"`, dicts) crash `int(...)`; `most_cited_domains` non-list crashes iteration.

## Steps
1. In `search-silo/search_silo/api.py`, add small helpers near `_is_costs_contracts_domain`:
   - `_as_dict(value)` → `value` if `dict` else `{}`
   - `_as_list(value)` → `value` if `list` else `[]`
   - `_safe_int(value)` → bool→int, `int(value)`, fallback `int(float(value))`, fallback `0` on `TypeError`/`ValueError`/`OverflowError`.
2. Apply helpers throughout `build_site_developments` (`pack`, `silo_map`, `silo_summary`, `briefs`, `leaderboard`, `generated_pages`, `citation_report`, `brief`, `geo`, `dc`, `missing_data`, `serp_obj`, `competitors`, `e_data`, `most_cited_domains`, numeric counts). Use `bool(silo_map)` for `has_silo_map` / `silo_map_summary.available`.
3. Add resilience tests in `search-silo/tests/test_studio_preload_and_developments.py` (`TestDevelopmentsPayloadAndApi`):
   - Pure-builder malformed-pack test covering all non-dict/non-list/non-numeric shapes mixed with valid brief/engine rows.
   - Endpoint test patching `store_for`, `competitors.leaderboard`, and `ai_visibility.citation_report` to return malformed payloads and asserting both `/developments` and `/content-pack` return HTTP 200 with `available: True`.

## Non-goals
- No change to endpoint URLs, response schema, valid-data values, Cloud SQL schema, or dependencies.
- No billing relink, live deploy spend, or paid provider probes.

## Verification
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_studio_preload_and_developments.py" -v`
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_studio_ui.py" -v`
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_hydrogen_api_routes.py" -v`
- Full suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Billing/deploy re-check (read-only `gcloud`).

### Observed Results
- `test_studio_preload_and_developments.py`: `Ran 13 tests in 0.440s` — `OK` (exit 0; both new resilience tests pass).
- `test_studio_ui.py`: `Ran 5 tests in 0.370s` — `OK` (exit 0).
- `test_hydrogen_api_routes.py`: `Ran 22 tests in 8.963s` — `OK` (exit 0).
- Full suite (`search-silo/tests`): `Ran 686 tests in 67.316s` — `OK` (exit 0).
- `git diff --stat`: `search-silo/search_silo/api.py | 76 ++++---`, `search-silo/tests/test_studio_preload_and_developments.py | 248 +++++++++++++++++++++`, `2 files changed, 297 insertions(+), 27 deletions(-)`.
- Read-only billing / deploy re-check (23:18Z, exit 0; no relink, deploy, or paid probe performed):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)"` → `False	legalai`
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)"` → `billingAccounts/015094-392C87-F3FF6E	True`
  - `gcloud run services describe search-silo-api --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.conditions[0].status,status.conditions[0].message)"` → `search-silo-api	search-silo-api-00049-zlg	True	`
  - Deployment remains **BLOCKED** because linked billing account `015094-392C87-F3FF6E` is closed (`open=False`); live revision unchanged at `search-silo-api-00049-zlg`.

## Done Criteria
- [x] `build_site_developments` handles non-dict/non-list/non-numeric DB rows without raising and preserves valid outputs.
- [x] `/silo/site/{own_domain}/developments` and `/silo/site/{own_domain}/content-pack` return HTTP 200 on malformed store/provider data.
- [x] Targeted and full Search Silo tests pass.
- [ ] Live Cloud Run deployment & live `/health` verification — **BLOCKED** by closed GCP billing account `015094-392C87-F3FF6E` (`open=False`).
