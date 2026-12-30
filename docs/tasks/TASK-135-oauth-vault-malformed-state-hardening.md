# TASK-135: Harden Search Silo OAuth token/disconnect and vault section handling against malformed credential state

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T02:02:00Z
- **Skill**: orchestrator-loop

## Goal
Ensure Search Silo OAuth token inspection/refresh/disconnect and `Vault` section reads/writes degrade safely (no raw `KeyError`/`AttributeError`/`ValueError`, no false "connected" status, and no revoke attempts for malformed credentials) when stored credential JSON is malformed or unexpected, while preserving existing valid behavior and damaged-file safety.

## Gap found (probe 2026-12-30T02:03Z)
- Pre-fix probe reproduced:
  1. Saved token `{"connected_at": 1}` with no `refresh_token` and a configured client: `OAuth.info()` claimed connected with `broken: False`; `OAuth.token()` raised `KeyError: 'refresh_token'`; `OAuth.disconnect()` raised `KeyError` and failed to remove the local token.
  2. `OAuth._remember('bing', {"access_token": "at", "expires_in": "not-a-number"})` raised `ValueError`; `finish()` parsed `refresh_token_expires_in` without error handling; `start('unknown_kind', ...)` raised `KeyError` instead of a clean error.
  3. `Vault` containing raw JSON `{"google": ["bad-list"], "bing": "bad-str"}`: `get()` raised `AttributeError: 'list' object has no attribute 'get'`; `put()` raised `AttributeError: 'list' object has no attribute 'update'`; `drop()` raised `AttributeError: 'str' object has no attribute 'pop'`; `section()` raised `ValueError: dictionary update sequence element #0 has length 8; 2 is required`.

## Steps
1. `search-silo/search_silo/oauth.py`:
   - `start(kind, redirect_uri)`: raise clean `ValueError("This service has no browser sign-in.")` for unknown kind.
   - `finish()`: validate non-empty string `refresh_token` and `access_token` before saving (raise `ProviderError`); guard `refresh_token_expires_in` parsing with `try/except (TypeError, ValueError)` → `ProviderError(..., "the sign-in server returned an invalid token lifetime")`; call `_remember(kind, data)` before persisting tokens.
   - `_remember()`: validate non-empty string `access_token` → `ProviderError(..., "the sign-in server returned no access token")`; parse `expires_in` with `(TypeError, ValueError)` fallback to `3600`.
   - `info(kind)`: return `None` for unknown kind, non-dict saved state, or missing/non-string/empty `refresh_token`.
   - `token(kind)`: return `None` for unknown kind, missing/non-string/empty refresh token, or missing client; validate refreshed `access_token` is non-empty string; update refresh token only when the new token is a non-empty string and differs; return `_remember(kind, data)`.
   - `disconnect(kind)`: only call the Google revoke endpoint for a known Google kind with a non-empty string refresh token; always `forget(kind)` and return `revoked`.
2. `search-silo/search_silo/vault.py`:
   - Add `_bucket(data, section)` returning the section dict only when `isinstance(value, dict)` else `{}`.
   - Use `_bucket` in `get`, `section`, `put`, and `drop` so malformed sections behave as empty and are replaced/normalized on write; preserve other sections; keep `names()` and damaged-bytes `RuntimeError` / file preservation unchanged.
3. Add `search-silo/tests/test_oauth_vault_malformed_state.py` with 10 tests (`OAuthMalformedStateTests` 5, `VaultMalformedSectionTests` 5).

## Non-goals
- No changes to OAuth endpoints/scopes, cloud vault sync, studio UI, API routes, waterfall runtime, contracts, billing, deploy, or paid probes.
- No change to valid-token behavior or `OAuth.KINDS` provider metadata.

## Verification
- New tests: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_oauth_vault_malformed_state.py" -v`
- Targeted OAuth/vault regressions: `Push-Location search-silo/tests; $env:PYTHONPATH='..'; python -m unittest test_app test_cloud_vault_token_sources test_oauth_popup_diagnostics test_enterprise_vault_and_multi test_vault_and_redirects test_security_vault_net test_vault_and_http_hardening test_vault_and_egress_security test_vault_ssrf_ui`
- Full Search Silo suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Full waterfall gate, contracts, and spec validators.
- Read-only billing / Cloud Run re-check (`gcloud`).

### Observed Results
- New tests: `test_oauth_vault_malformed_state.py` **Ran 10 tests in 0.129s — OK** (`EXIT=0`).
- Targeted regressions (9 files): **Ran 82 tests in 30.942s — OK** (`EXIT=0`).
- Contracts (from `waterfall-contracts`): `python -m unittest discover -s tests` → **Ran 191 tests in 3.606s — OK (skipped=1)** (`EXIT_UT=0`); `python scripts/validate_contracts.py --spec ../full_enterprise_waterfall_v4_8_audit_clean.json --contracts contracts --brief spec/BRIEF_FIELDS.md` → **60 passed, 0 failed** (`EXIT_VC=0`).
- Spec validators (repo root): `python scripts/claude_validate_waterfall_spec.py full_enterprise_waterfall_v4_8_audit_clean.json` → **27 passed, 0 failed** (`EXIT_SPEC=0`); `python scripts/patch_and_validate_waterfall_v4_8_17_spec.py --check-only` → `[PASS]` all 4 production specs, `pending_changes=0 | errors=0` (`EXIT_P17=0`).
- Full Search Silo suite (`$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`): final standalone run **Ran 731 tests in 72.851s — OK** (`EXIT=0`; expected stderr log noise `Failed to decrypt vault credential keys/...: InvalidToken` from tests). Earlier environmental Windows resource-quota attempts recorded verbatim: run 1 (concurrent with validators) `Ran 731 tests in 77.276s — FAILED (failures=3, errors=35)` (`OSError: [WinError 1816] Not enough quota...` temp failures; failures in `test_jobs.TestRunSite.test_import_gsc_and_bing_save_both_slices`, `test_security.TestUrlSafety.test_audit_reports_unsafe_url_instead_of_fetching`, `test_security.TestUrlSafety.test_unreachable_robots_means_do_not_fetch`), isolated rerun `test_lows test_jobs test_security -v` **Ran 83 tests in 5.972s — OK** (`EXIT=0`); run 2 (standalone) `Ran 731 tests in 68.590s — FAILED (errors=1)` (`test_studio_preload_and_developments.TestDevelopmentsPayloadAndApi.test_content_pack_and_developments_normalize_country_query` → `sqlite3.OperationalError: unable to open database file` at `store.py:285`), isolated rerun `test_studio_preload_and_developments -v` **Ran 14 tests in 1.454s — OK** (`EXIT=0`); run 3 aborted early (`...E`, `EXIT=1`) with Windows resource quota (`fork/exec cmd.exe: Not enough quota is available to process this command`) during hook execution.
- Full waterfall gate (`python -m pytest waterfall-content-os/waterfall-content-os/tests -q`): **398 passed in 39.86s** (`EXIT_WF=0`).
- Read-only billing / Cloud Run re-check (2026-12-30T02:07Z):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False\tlegalai`
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/015094-392C87-F3FF6E\tTrue`
  - `gcloud run services describe search-silo-api --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.conditions[0].status,status.conditions[0].message)" --quiet` → `search-silo-api\tsearch-silo-api-00049-zlg\tTrue\t`
  - `gcloud run services describe seo-waterfall-v2-runner --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.traffic[0].percent)" --quiet` → `seo-waterfall-v2-runner\tseo-waterfall-v2-runner-00024-2n2\t100`
  - **Deployment BLOCKED:** linked billing account `015094-392C87-F3FF6E` is closed (`open=False`); no billing relink, Cloud Build, deploy, or paid probe was run. Live revisions remain `search-silo-api-00049-zlg` and `seo-waterfall-v2-runner-00024-2n2`, which predate TASK-135.

## Done Criteria
- [x] OAuth token info/token/refresh/disconnect/start handle unknown kinds and malformed saved/returned token state without raw exceptions or false connected status.
- [x] `Vault` get/section/put/drop treat malformed section values as empty while preserving other sections and damaged-file protection.
- [x] New and targeted Search Silo tests pass; full waterfall/contract/spec checks pass (full Search Silo suite result recorded verbatim).
- [x] Docs (`CURRENT_STATUS.md`, task file) updated with evidence and deployment blocker.
- [x] Live deployment / live revision verified or exact billing blocker recorded — **BLOCKED** by closed billing account `015094-392C87-F3FF6E` (`open=False`).
