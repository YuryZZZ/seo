# TASK-137: Tolerate malformed absolute request targets in Search Silo log analysis

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T02:36:00Z
- **Skill**: orchestrator-loop

## Goal
Prevent `search-silo/search_silo/log_analysis.py` from crashing when parsing log lines containing malformed absolute-form request targets (for example invalid IPv6 brackets such as `http://[::1` or invalid ports). `_clean_path` must return `None` on `ValueError` from `urllib.parse.urlsplit`, `_parse_json` and `_parse_access` must return `None` (unparseable) instead of propagating exceptions, and `analyse()` must count such lines as `unparsed` while continuing to reduce valid absolute `http://`/`https://` targets to path+query (including uppercase scheme).

## Gap found (probes 2026-12-30T02:36Z–02:37Z)
- Pre-fix probe (exit 0, recorded in `t137_pre.txt`):
  - `parse_line('{"path":"http://[::1","status":200,"ua":"GPTBot/1.0"}')` → `EXC: ValueError Invalid IPv6 URL`
  - `parse_line('1.2.3.4 - - [30/Dec/2026:02:00:00 +0000] "GET http://[::1 HTTP/1.1" 200 12 "-" "GPTBot/1.0"')` → `EXC: ValueError Invalid IPv6 URL`
  - Valid absolute target `GET http://example.com/a?b=1 HTTP/1.1` parsed correctly (`path: '/a?b=1'`)
  - `analyse([...])` containing a malformed target → `ANALYSE_EXC: ValueError Invalid IPv6 URL`
- Post-fix probe (2026-12-30T02:37Z, exit 0, recorded in `t137_post.txt`):
  - `json_malformed -> None`
  - `access_malformed -> None`
  - `valid_abs -> {'ip': '1.2.3.4', ..., 'path': '/a?b=1', ...}`
  - `uppercase_https -> {'ip': '1.2.3.4', ..., 'path': '/path?q=2', ...}`

## Steps
1. `search-silo/search_silo/log_analysis.py`:
   - `_clean_path(raw: str) -> str | None`: match absolute URLs case-insensitively (`raw.lower().startswith(("http://", "https://"))`), wrap `urllib.parse.urlsplit(raw)` in `try/except ValueError: return None`, and return `None` if no host/netloc is present.
   - `_parse_json`: compute `path = _clean_path(str(raw_path))`; return `None` when `path is None`; populate `path=path`.
   - `_parse_access`: compute `path = _clean_path(request[1])`; return `None` when `path is None`; populate `path=path`.
2. Add `search-silo/tests/test_log_analysis_malformed_request_target.py` with 5 tests (`MalformedRequestTargetTests`):
   - JSON malformed IPv6 target returns `None`.
   - Combined access-log malformed IPv6 target returns `None`.
   - Valid absolute target reduces to `/a?b=1`.
   - Uppercase `HTTPS://` absolute target normalises to `/path?q=2`.
   - `analyse` skips malformed targets as `unparsed` (`lines=3, parsed=1, unparsed=2`, Googlebot hits=1, `top_paths` `/ok`).

## Non-goals
- No changes to bot classification, log file ingestion, waterfall runtime, contracts, OAuth/vault, studio UI, API routes, billing, deploy, or paid probes.
- No change to valid request path/query reduction or `analyse` aggregation semantics for parseable lines.

## Verification
- Pre/post probes via `python -` with `$env:PYTHONPATH='search-silo'`.
- New tests: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_log_analysis_malformed_request_target.py" -v`
- Targeted Search Silo regressions: `Push-Location search-silo/tests; $env:PYTHONPATH='..'; python -m unittest test_log_analysis test_log_analysis_malformed_request_target -v`
- Full Search Silo suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Full waterfall gate, contracts, and spec validators.
- Read-only billing / Cloud Run re-check (`gcloud`).

### Observed Results
- Pre-fix probe: `EXC: ValueError Invalid IPv6 URL` (JSON and Combined), `ANALYSE_EXC: ValueError Invalid IPv6 URL`; valid absolute target returned `path: '/a?b=1'`.
- Post-fix probe: `json_malformed -> None`, `access_malformed -> None`, `valid_abs -> path '/a?b=1'`, `uppercase_https -> path '/path?q=2'` (`EXIT=0`).
- New tests: `test_log_analysis_malformed_request_target.py` **Ran 5 tests in 0.007s — OK** (`NEW_EXIT=0`).
- Targeted regressions (`test_log_analysis test_log_analysis_malformed_request_target`): **Ran 27 tests in 0.015s — OK** (`TARGETED_EXIT=0`).
- Full Search Silo suite:
  - First run (`FULL_EXIT=1`): **Ran 744 tests in 62.930s — FAILED (errors=1)**; `test_multitenant_isolation_and_budgets.TestGcsUploadNoRedirectS10.test_s10_no_redirect_opener_blocks_redirects_carrying_bearer_token` raised `ConnectionAbortedError: [WinError 10053] An established connection was aborted by the software in your host machine` in `http.no_redirect_urlopen`. Isolated rerun of `test_multitenant_isolation_and_budgets`: **Ran 12 tests in 1.752s — OK** (`ISO_MT_EXIT=0`).
  - Standalone rerun (`FULL2_EXIT=0`): **Ran 744 tests in 51.724s — OK** (739 baseline + 5 new; known stderr log noise `Vault credential decryption failed (InvalidToken)`, `Rejected untrusted Langfuse host...`, `ResourceWarning`).
- Full waterfall gate (`python -m pytest waterfall-content-os/waterfall-content-os/tests -q`): **398 passed in 48.26s** (`WF_EXIT=0`).
- Contracts (from `waterfall-contracts`): `python -m unittest discover -s tests` → **Ran 191 tests in 2.202s — OK (skipped=1)** (`C1_EXIT=0`); `python scripts/validate_contracts.py --spec ../full_enterprise_waterfall_v4_8_audit_clean.json --contracts contracts --brief spec/BRIEF_FIELDS.md` → **60 passed, 0 failed** (`C2_EXIT=0`).
- Spec validators (repo root): `python scripts/claude_validate_waterfall_spec.py full_enterprise_waterfall_v4_8_audit_clean.json` → **27 passed, 0 failed** (`S1_EXIT=0`). `python scripts/patch_and_validate_waterfall_v4_8_17_spec.py --check-only`: the chained run exited with Windows code `-2146233082` before capturing patcher output; the first standalone retry failed with a transient Windows hook error (`0xc0000044` / `STATUS_COMMITMENT_LIMIT`); the final standalone retry succeeded (`S2B_EXIT=0`) with `[PASS]` on all 4 production specs, `pending_changes=0 | errors=0` each.
- Read-only billing / Cloud Run re-check (2026-12-30T02:38:11Z):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False\tlegalai` (`BILLING_EXIT=0`)
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/015094-392C87-F3FF6E\tTrue` (`PROJ_BILLING_EXIT=0`)
  - `gcloud run services describe search-silo-api --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.conditions[0].status,status.conditions[0].message)" --quiet` → `search-silo-api\tsearch-silo-api-00049-zlg\tTrue\t` (`SS_DESC_EXIT=0`)
  - `gcloud run services describe seo-waterfall-v2-runner --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.traffic[0].percent)" --quiet` → `seo-waterfall-v2-runner\tseo-waterfall-v2-runner-00024-2n2\t100` (`WF_DESC_EXIT=0`)
  - **Deployment BLOCKED:** linked billing account `015094-392C87-F3FF6E` is closed (`open=False`); no billing relink, Cloud Build, deploy, or paid probe was run. Live revisions remain `search-silo-api-00049-zlg` and `seo-waterfall-v2-runner-00024-2n2`, which predate TASK-137.

## Done Criteria
- [x] Malformed absolute request targets (`http://[::1`, etc.) in JSON and Combined logs return `None` from `parse_line` instead of raising `ValueError`.
- [x] `analyse()` treats lines with malformed targets as `unparsed` without crashing.
- [x] Valid `http://`/`https://` absolute targets (including uppercase scheme) still reduce to path+query.
- [x] New, targeted, full Search Silo, waterfall, contract, and spec checks pass.
- [x] Docs (`CURRENT_STATUS.md`, task file) updated with evidence and deployment blocker.
- [x] Live deployment / live revision verified or exact billing blocker recorded — **BLOCKED** by closed billing account `015094-392C87-F3FF6E` (`open=False`).
