# TASK-134: Search Silo vault DB-target consistency, DATABASE_URL fallback, and OAuth token-source coverage

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T01:01:44Z
- **Skill**: orchestrator-loop

## Goal
Align Search Silo vault, API, and job persistence target resolution so every component honours
the same database-target precedence (`explicit path` → `SEARCH_SILO_DB` → `DATABASE_URL` →
`"search_silo.db"`), ensure OAuth popup/sync token sources read from the configured target,
and ensure deleting a saved API key via the vault also clears stale in-process env values.

## Gap found (probe 2026-12-30T01:00Z)
- `Store.__init__` and `cli._db_path` resolve the DB target as explicit → `SEARCH_SILO_DB` →
  `DATABASE_URL` → `"search_silo.db"`. However:
  1. `cloud_vault._open_existing_vault_store()` inspected only `SEARCH_SILO_DB`, so when
     Search Silo was configured with `DATABASE_URL` alone it returned `None`; vault sync and
     OAuth refresh-token sources silently became no-ops.
  2. `api._vault_store()` checked only `SEARCH_SILO_DB`, so writes to provider keys, OAuth
     clients, and popups went to a local `search_silo.db` instead of the configured target.
  3. `jobs.db_path_for()` checked only `SEARCH_SILO_DB`, so `api.store_for(domain)` (which
     calls `jobs.db_path_for(None, domain)`) returned per-domain local SQLite paths instead of
     the configured `DATABASE_URL` Postgres DSN, causing split-brain persistence between API
     store calls and the vault/jobs.
- `cloud_vault.save_api_keys` deleted the encrypted vault row via `delete_cloud_credential`,
  but left a stale value in `os.environ[name]` for the lifetime of the process.

## Steps
1. Add `resolve_db_target(path: str | None = None) -> str` in `search-silo/search_silo/store.py`
   (explicit stripped → `SEARCH_SILO_DB` stripped → `DATABASE_URL` stripped → `"search_silo.db"`)
   and use it in `Store.__init__`.
2. Update `search-silo/search_silo/cloud_vault.py`:
   - `_open_existing_vault_store()` resolves the target as
     `SEARCH_SILO_DB` or `DATABASE_URL` (stripped). If `is_postgres_dsn(target)` it returns
     `Store(target)`. If it is an existing SQLite path it returns `Store(target)`. Otherwise
     it returns `None` so `_sync_vault_if_present()` does not create an empty local DB on
     requests when no target exists.
   - `save_api_keys` deletion branch checks whether a vault entry existed before deleting and,
     if so, pops `os.environ[name]` so deleted keys are no longer active in-process.
3. Update `search-silo/search_silo/api.py`: `_vault_store()` returns `Store()` so it honours
   the shared target precedence.
4. Update `search-silo/search_silo/jobs.py`: import `Store, resolve_db_target` and resolve
   `db_path_for(db, domain)` base via `resolve_db_target(db)` before applying the per-domain
   suffix only for non-Postgres targets.
5. Add `search-silo/tests/test_cloud_vault_token_sources.py` with 19 tests covering
   `resolve_db_target` precedence, `_open_existing_vault_store` Postgres/SQLite/missing
   behavior, `_vault_store` fallback, `jobs.db_path_for` Postgres passthrough, env sync
   preserving externally injected secrets, and deletion clearing env only when a vault row
   existed.

## Non-goals
- No change to `sync_cloud_credentials_to_env` clearing semantics (must preserve Cloud Run
  `secretKeyRef` env vars such as `BING_WEBMASTER_API_KEY`, `GOOGLE_CLIENT_ID/SECRET`,
  `MS_CLIENT_ID/SECRET` when absent from the vault).
- No studio client-side `saveProviderKeys` change (already blocks empty values).
- No prompt, contract, waterfall runtime, billing, deploy, or paid-probe changes.

## Verification
- `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_cloud_vault_token_sources.py" -v`
- Targeted regression suites: `test_enterprise_vault_and_multi.py`, `test_jobs.py`,
  `test_postgres_and_schedule.py`, `test_api.py`, `test_vault_and_redirects.py`,
  `test_security_vault_net.py`, `test_vault_and_http_hardening.py`.
- Full Search Silo suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Full waterfall gate, contracts, and spec validators.
- Read-only billing / Cloud Run re-check (`gcloud`).

### Observed Results
- New tests: `test_cloud_vault_token_sources.py` **Ran 19 tests in 1.107s — OK** (`EXIT=0`).
- Targeted regressions (all `EXIT=0`):
  - `test_enterprise_vault_and_multi.py`: **Ran 7 tests in 3.530s — OK**
  - `test_jobs.py`: **Ran 31 tests in 1.740s — OK**
  - `test_postgres_and_schedule.py`: **Ran 5 tests in 0.034s — OK**
  - `test_api.py`: **Ran 13 tests in 0.957s — OK**
  - `test_vault_and_redirects.py`: **Ran 5 tests in 1.117s — OK**
  - `test_security_vault_net.py`: **Ran 5 tests in 2.371s — OK**
  - `test_vault_and_http_hardening.py`: **Ran 6 tests in 4.363s — OK**
- Full Search Silo suite: **Ran 721 tests in 121.245s — FAILED (failures=1)**: only
  `test_hydrogen_studio_ui.HydrogenStudioUiTests.test_js_syntax_and_security_invariants_preserved`
  failed with `node:fs:539 Error: UNKNOWN: unknown error, open 'C:\Temp\tmpn3ldt1u8\studio.js'`
  (environmental Windows tempfile access error, also seen earlier as `WinError 1816` temp quota
  errors on retry; unrelated to TASK-134). Isolated rerun of `test_hydrogen_studio_ui.py -v`:
  **Ran 7 tests in 0.167s — OK** (`EXIT=0`).
- Contracts (from `waterfall-contracts`): `python -m unittest discover -s tests` → **Ran 191 tests in 3.715s — OK (skipped=1)** (`EXIT_UT=0`); `python scripts/validate_contracts.py --spec ../full_enterprise_waterfall_v4_8_audit_clean.json --contracts contracts --brief spec/BRIEF_FIELDS.md` → **60 passed, 0 failed** (`EXIT_VC=0`).
- Spec validators (repo root): `python scripts/claude_validate_waterfall_spec.py full_enterprise_waterfall_v4_8_audit_clean.json` → **27 passed, 0 failed** (`EXIT_SPEC=0`); `python scripts/patch_and_validate_waterfall_v4_8_17_spec.py --check-only` → `[PASS]` all 4 production specs, `pending_changes=0 | errors=0` (`EXIT_P17=0`).
- Full waterfall gate: `python -m pytest waterfall-content-os/waterfall-content-os/tests -q` → **398 passed in 69.09s** (`EXIT_WF=0`).
- Read-only billing / Cloud Run re-check (2026-12-30T01:57Z):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False\tlegalai` (`EXIT_BA=0`)
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/015094-392C87-F3FF6E\tTrue` (`EXIT_BP=0`)
  - `gcloud run services describe search-silo-api --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.conditions[0].status,status.conditions[0].message)" --quiet` → `search-silo-api\tsearch-silo-api-00049-zlg\tTrue\t` (`EXIT_SILO=0`)
  - `gcloud run services describe seo-waterfall-v2-runner --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.traffic[0].percent)" --quiet` → `seo-waterfall-v2-runner\tseo-waterfall-v2-runner-00024-2n2\t100` (`EXIT_WF=0`)
  - **Deployment BLOCKED:** linked billing account `015094-392C87-F3FF6E` is closed (`open=False`); no billing relink, Cloud Build, deploy, or paid probe was run. Live revisions remain `search-silo-api-00049-zlg` and `seo-waterfall-v2-runner-00024-2n2`, which predate TASK-134.

## Done Criteria
- [x] Vault, API, and job modules share one DB-target resolution rule including `DATABASE_URL`.
- [x] OAuth token/vault sync reads from the configured Postgres or existing SQLite target and does not create empty local DBs when unconfigured.
- [x] Deleting a saved API key clears a stale in-process env value only when a vault entry existed, while preserving externally injected env secrets.
- [x] New and targeted Search Silo tests pass; full waterfall/contract/spec checks pass; the single full-suite failure is documented verbatim as an environmental tempfile error and passes in isolation.
- [x] Docs (`CURRENT_STATUS.md`, task file) updated with evidence and deployment blocker.
- [x] Live deployment / live revision verified or exact billing blocker recorded — **BLOCKED** by closed billing account `015094-392C87-F3FF6E` (`open=False`).
