# TASK-132: Normalize URL/Query and OAuth Inputs on Remaining Search Silo API Routes

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T00:42:00Z
- **Skill**: orchestrator-loop

## Goal
Close residual input-normalization and validation gaps on the remaining `search-silo/search_silo/api.py` routes left after TASK-131: URL/site query inputs (`GET /audit`, `GET /site-audit`, `GET /ai/access`, `GET /ai/ready`), keyword/query list bodies (`POST /research`, `POST /serp-features`, `POST /ai/citations`), and OAuth provider inputs (`POST /silo/providers/oauth-client`, `POST /silo/providers/oauth-popup`), without changing `POST /volumes` or existing provider/vault semantics.

## Gap found
1. `GET /audit` and `GET /site-audit` did not strip query values, so padded whitespace-only values passed Pydantic `min_length=1` and reached `audit_url` / `site_audit.audit_site` (and `/site-audit?save=true` opened a store via `store_for` first). `GET /ai/access` and `GET /ai/ready` used bare `str` query parameters with no `Query` length bounds and did not reject whitespace-only values.
2. Keyword/query list bodies in `POST /research` (`keywords`), `POST /serp-features` (`keywords`), and `POST /ai/citations` (`queries`) were forwarded as raw lists: Pydantic list bounds allow whitespace-only entries, padded/mixed-case/duplicate entries were not normalized, and blank-only lists reached `store_for(dom)` and provider/librarian calls instead of returning HTTP `422`.
3. `POST /silo/providers/oauth-client` accepted whitespace-only `client_id`/`client_secret` (because Pydantic `min_length=3` counts whitespace) and persisted padded credentials to the Cloud SQL vault; `POST /silo/providers/oauth-popup` accepted padded/mixed-case `service` such as `"  BING  "` (rejected instead of normalized) and `"   "`.

## Steps
1. Add `_clean_keywords(raw: list[str]) -> list[str]` in `search-silo/search_silo/api.py` (`" ".join((item or "").split()).lower()`, drop empty entries, dedupe preserving order).
2. `GET /audit`: strip `url`, raise HTTP `422` (`"url is required"`) when blank. `GET /site-audit`: strip `site`, raise HTTP `422` (`"site is required"`) before `store = store_for(...) if save else None`, pass stripped `site` to `site_audit.audit_site`.
3. `GET /ai/access`: change `site` to `Query(..., min_length=1, max_length=MAX_SITE_CHARS)`, strip, reject blank with HTTP `422` (`"site is required"`). `GET /ai/ready`: change `url` to `Query(..., min_length=1, max_length=2048)`, strip, reject blank with HTTP `422` (`"url is required"`).
4. `POST /research`: normalize `req.keywords` via `_clean_keywords`; reject empty result with HTTP `422` (`"keywords are required"`) before `store_for(dom)`; pass normalized list to `competitors.research` and the Langfuse trace payload.
5. `POST /serp-features`: when `req.keywords` is supplied, normalize via `_clean_keywords` and reject empty result with HTTP `422` before `store_for(dom)`; when omitted/empty, keep `store.all_keywords(country)` fallback.
6. `POST /ai/citations`: normalize `req.queries` via `_clean_keywords`; reject empty result with HTTP `422` (`"queries are required"`) before `store_for(dom)`; pass normalized list to `ai_visibility.citation_check` and the Langfuse trace payload.
7. `POST /silo/providers/oauth-client`: strip `req.client_id` and `req.client_secret`; if either stripped length is `< 3`, raise HTTP `422` (`"client_id and client_secret are required (min 3 chars)"`) before `_vault_store()`; persist stripped values via `cloud_vault.save_oauth_client`.
8. `POST /silo/providers/oauth-popup`: normalize `service = (req.service or "").strip().lower()`; reject empty or unsupported services with HTTP `422` (`f"Unsupported popup OAuth service: {req.service}"`); use normalized `service` for `family`, `start_popup_oauth`, `_set_oauth_cookies`, and the returned `"service"` field.
9. Add regression tests in `search-silo/tests/test_hydrogen_api_routes.py`: `_clean_keywords` assertion in `test_helpers_normalization`, plus 3 methods in `TestInputNormalizationAndHardening` (`test_audit_site_audit_and_ai_routes_normalization_and_bounds`, `test_research_serp_features_and_citations_keyword_normalization`, `test_oauth_client_and_popup_whitespace_and_case_normalization`).

## Non-goals
- No changes to `POST /volumes` keyword handling.
- No new endpoints, dependencies, or vault/OAuth/provider-key storage changes.
- No billing relink, live deploy, or paid provider probes.
- No unrelated refactors.

## Verification
- Targeted:
  - `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_api.py" -v`
  - `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_hydrogen_api_routes.py"`
- Full suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Billing/deploy re-check (read-only `gcloud`).

### Observed Results
- Targeted tests:
  - `test_api.py`: `Ran 13 tests in 0.783s — OK` (`EXIT=0`).
  - `test_hydrogen_api_routes.py`: `Ran 33 tests in 10.075s — OK` (`EXIT2=0`).
- Full Search Silo suite: `Ran 698 tests in 64.431s — OK` (`EXIT_FULL=0`).
- Scoped diff: `2 files changed, 271 insertions(+), 13 deletions(-)` (`search-silo/search_silo/api.py`, `search-silo/tests/test_hydrogen_api_routes.py`).
- Read-only billing / Cloud Run re-check (2026-12-30T00:45Z):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False\tlegalai` (`EXIT_BA=0`)
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/015094-392C87-F3FF6E\tTrue` (`EXIT_BP=0`)
  - `gcloud run services describe search-silo-api --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.conditions[0].status,status.conditions[0].message)" --quiet` → `search-silo-api\tsearch-silo-api-00049-zlg\tTrue\t` (`EXIT_CR=0`)
  - **Deployment BLOCKED:** linked billing account `015094-392C87-F3FF6E` is closed (`open=False`); no billing relink, deploy, or paid probe performed. Live revision remains `search-silo-api-00049-zlg`, which predates TASK-132.

## Done Criteria
- [x] URL/site query routes (`/audit`, `/site-audit`, `/ai/access`, `/ai/ready`) strip inputs, reject blank/over-length with HTTP `422`, and do not open stores before validation on `/site-audit`.
- [x] Keyword/query list routes (`/research`, `/serp-features`, `/ai/citations`) normalize, dedupe, and reject blank-only lists with HTTP `422` before `store_for`.
- [x] OAuth client and popup routes strip/normalize whitespace and case and reject invalid credentials/services with HTTP `422` before vault/store access.
- [x] Targeted and full Search Silo tests pass.
- [ ] Live Cloud Run deployment & live `/health` verification — **BLOCKED** by closed GCP billing account `015094-392C87-F3FF6E` (`open=False`); live revision remains `search-silo-api-00049-zlg`.
