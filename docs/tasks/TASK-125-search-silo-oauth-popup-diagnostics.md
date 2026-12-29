# TASK-125: Search Silo OAuth Popup Diagnostics & Provider Auth Hints

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-29T23:00:00Z
- **Skill**: orchestrator-loop

## Goal
Make Search Silo Studio Connections explain *why* Bing Webmaster Tools (and other popup OAuth cards) show `Needs Popup Sign-In` or fail to authorize, instead of a bare badge and raw/unsanitized popup-start errors — while never exposing secrets, client IDs, or API keys in API responses.

## Gap found
1. **Studio Connections UI showed only `Needs Popup Sign-In` for Bing** even though `Microsoft / Bing OAuth Client (Configured via env)` was configured, because no Bing OAuth token existed yet and no `BING_WEBMASTER_API_KEY` was active. Users saw Google cards `Connected` and Bing `Needs Popup Sign-In` with no reason or remediation path.
2. **`POST /silo/providers/oauth-popup` did not sanitize popup-start errors**: missing OAuth client `ValueError` fell through to the global `_bad_value` handler as raw HTTP 422 detail, and unexpected `start_popup_oauth` exceptions had no local handling (HTTP 500) instead of clean, sanitized HTTP 400.
3. `/silo/providers` returned `connected` / `auth_mode` / `oauth_connected` per service but no non-secret diagnostic `hint`.

## Steps
1. In `search-silo/search_silo/api.py` (`silo_enterprise_providers`), compute a static non-secret `hint` for each disconnected popup OAuth service:
   - Missing OAuth client → tell user to save Client ID & Secret in Connections or set the corresponding env vars (`GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` for Google, `BING_CLIENT_ID`/`BING_CLIENT_SECRET` for Bing), plus mention `BING_WEBMASTER_API_KEY` alternative for Bing.
   - Bing with client configured but disconnected → instruct to click `Authenticate via Popup` or save `BING_WEBMASTER_API_KEY` in vault.
   - Google Ads with Google client configured but `GOOGLE_ADS_DEVELOPER_TOKEN`/`GOOGLE_ADS_CUSTOMER_ID` missing → tell user to save both vault fields then authorize via popup.
   - Connected services → `hint: ""`.
2. In `search-silo/search_silo/api.py` (`silo_start_oauth_popup`), catch `ValueError` (missing OAuth client) as sanitized HTTP `422` and other unexpected exceptions as sanitized HTTP `400` (`_sanitize_error_text`), while preserving `422` for unknown services.
3. In `search-silo/search_silo/web/studio.html` (`renderConnectionsView`), render `info.hint` under disconnected OAuth cards (`data-role="oauth-hint"`) and as a `title` tooltip on the `Needs Popup Sign-In` pill, fully escaped via `escapeHtml(...)` with zero inline event handlers.
4. Add `search-silo/tests/test_oauth_popup_diagnostics.py` covering missing-client 422s, no-client hints, Bing API-key connected state without secret leakage, Bing configured-client hint + popup URL, Google Ads missing-env hint + deterministic Google popup, and studio UI escaping.

## Non-goals
- No changes to OAuth callback flow, token storage, Cloud SQL schema, billing, or paid provider probes.
- Do not return or interpolate any client ID, client secret, or API key in hints or responses.

## Verification
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_oauth_popup_diagnostics.py" -v`
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_studio_ui.py" -v`
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_enterprise_vault_and_multi.py" -v`
- Full Search Silo test suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- `git diff -- search-silo/search_silo/api.py search-silo/search_silo/web/studio.html`

### Observed Results
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_oauth_popup_diagnostics.py" -v` → **Ran 6 tests in 11.264s — OK**.
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_studio_ui.py" -v` → **Ran 5 tests in 0.556s — OK**.
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_enterprise_vault_and_multi.py" -v` → **Ran 7 tests in 12.172s — OK**.
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_hydrogen_api_routes.py" -v` → **Ran 22 tests in 16.668s — OK**.
- Full suite (`$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`) → **Ran 684 tests in 101.866s — OK**.
- Billing re-check: `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False\tlegalai`; `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/015094-392C87-F3FF6E\tTrue`.
- `git diff --stat -- search-silo/search_silo/api.py search-silo/search_silo/web/studio.html` → `2 files changed, 35 insertions(+), 2 deletions(-)` (`api.py` +31, `studio.html` +6/-2).

## Done Criteria
- [x] `/silo/providers` returns non-empty `hint` for disconnected popup OAuth services and clears `hint` when connected or API-key authenticated, with no secret leakage.
- [x] `POST /silo/providers/oauth-popup` returns sanitized HTTP 422 when OAuth client is unconfigured (and HTTP 400 for unexpected runtime errors) and HTTP 200 redirect URL when configured (Bing and Google).
- [x] Studio Connections UI renders the escaped hint under `Needs Popup Sign-In` cards without inline handlers.
- [x] New diagnostics tests pass and existing Search Silo UI/vault tests remain green.
- [ ] Live Cloud Run deployment & live `/health` verification — **BLOCKED** by closed GCP billing account `015094-392C87-F3FF6E` (`open=False`).
