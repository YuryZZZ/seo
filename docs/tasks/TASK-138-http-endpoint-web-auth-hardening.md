# TASK-138: Harden Search Silo HTTP endpoint URL validation and web_auth cookie/session parsing

- **Status**: DONE (validated locally; live GCP deployment withheld per local-first budget mode / awaiting explicit user deploy approval)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T09:09:00Z
- **Completed**: 2026-12-30T10:12:00Z
- **Skill**: orchestrator-loop (Neon-5 local orchestrator)

## Goal
Close two security/robustness gaps in Search Silo:
1. `search-silo/search_silo/http.py`:
   - `validate_credential_endpoint_url`: reject non-global IP literals (`not ip.is_global`, including CGNAT `100.64.0.1`, benchmarking `198.18.0.1`, TEST-NET `192.0.2.1`, IPv6 documentation `2001:db8::1`) even when `allow_any_public_https=True` or allow-listed, while preserving loopback allowance (`127.0.0.1`, `::1`, `localhost`) when `allow_localhost_http=True` or explicitly allow-listed; wrap `urllib.parse.urlsplit` and `parts.port` against `ValueError` and raise sanitized `ValueError` without echoing raw malformed input/secrets.
   - `no_redirect_urlopen`: guard `urlsplit` and `parts.port` against `ValueError` with a sanitized `ValueError`.
2. `search-silo/search_silo/web_auth.py`:
   - `_verify`: require `isinstance(token, str)`, catch `UnicodeEncodeError` when ASCII-encoding cookie body/signature (returning `None`), and require `exp` to be a finite non-boolean numeric value (`int | float`, not `bool`, `math.isfinite(exp)`) before comparing against `time.time()`.
   - `read_session`: require `isinstance(raw_email, str)` and non-empty stripped email before `.lower()`, returning `None` otherwise.

## Gap Found (Pre-fix vs Post-fix Probes)
- **Pre-fix (`HEAD` `ce79abd`):**
  - `validate_credential_endpoint_url("https://100.64.0.1/v1", allow_any_public_https=True)` → `ACCEPTED`
  - `validate_credential_endpoint_url("https://example.com:99999/v1", ...)` and `:abc` → `ACCEPTED`
  - `validate_credential_endpoint_url("https://[::1", ...)` and `no_redirect_urlopen("https://[::1")` → raw `ValueError: Invalid IPv6 URL`
  - `web_auth._verify("bad\u00e9body.sig")` → `UnicodeEncodeError: 'ascii' codec can't encode character '\xe9'`
  - `web_auth._verify` with signed payload `{"exp": "not-a-num"}` → `TypeError`; `exp=nan` / `exp=inf` → accepted
  - `web_auth.read_session` with signed payload `email=123` / `['a@b.com']` / `{'x': 1}` → `AttributeError`
- **Post-fix (working tree):**
  - All non-global IPs (`100.64.0.1`, `198.18.0.1`, `192.0.2.1`, `2001:db8::1`) → `ValueError: Private, loopback, metadata, or non-global IP endpoint rejected: <host>`
  - Malformed URLs & invalid ports (`https://[::1`, `:99999`, `:abc`) → `ValueError: Endpoint URL is malformed or has an invalid port.` (no raw echo)
  - `no_redirect_urlopen` malformed URLs/ports → `ValueError: Malformed URL for outbound request.`
  - `web_auth._verify` non-ASCII body, non-numeric/bool/NaN/inf `exp`, and `read_session` non-string `email` → `None`

## Changes Made
1. `search-silo/search_silo/http.py` (`+19/-12`):
   - Guarded `urlsplit` and `parts.port` in `no_redirect_urlopen` and `validate_credential_endpoint_url` with sanitized `ValueError` messages.
   - Added `or not ip.is_global` to the unsafe IP branch in `validate_credential_endpoint_url` while keeping loopback allowance for `allow_localhost_http` / explicit allow-list match.
   - Simplified `_match_host_entry` exact/wildcard matching.
2. `search-silo/search_silo/web_auth.py` (`+24/-5`):
   - Imported `math`; hardened `_verify` against non-string tokens, non-ASCII body/sig (`UnicodeEncodeError`), and non-numeric/bool/non-finite `exp`.
   - Hardened `read_session` against non-string or blank `email`.
3. `search-silo/tests/test_http_endpoint_and_web_auth_hardening.py` (new, 205 lines, 10 tests):
   - `TestHttpEndpointAndUrlopenHardening` (5 tests) and `TestWebAuthHardening` (5 tests).

## Non-goals
- No changes to waterfall runtime, contracts, studio UI, API routes, billing, GCP Cloud Run deployments, or paid probes.

## Verification (Observed)
- New unit tests (`test_http_endpoint_and_web_auth_hardening.py`): **Ran 10 tests in 0.024s — OK** (`EXIT=0`).
- Targeted 6-file Search Silo regression (`test_http_endpoint_and_web_auth_hardening`, `test_security_vault_net`, `test_security_auth_xss`, `test_hydrogen_api_routes`, `test_multitenant_isolation_and_budgets`, `test_log_analysis_malformed_request_target`): **Ran 72 tests in 226.675s — OK** (`EXIT=0`).
- Full Search Silo standalone suite (`$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`): **Ran 754 tests in 1415.052s — OK** (`EXIT=0`; 744 baseline + 10 new).
- Waterfall pytest gate (`python -m pytest waterfall-content-os/waterfall-content-os/tests -q`): **459 passed in 547.63s (0:09:07)** (`EXIT=0`).
- Contracts & spec validators:
  - `waterfall-contracts` unittest (`discover -s tests`): **Ran 191 tests in 67.489s — OK (skipped=1)** (`C1_EXIT=0`).
  - `validate_contracts.py`: **60 passed, 0 failed** (`C2_EXIT=0`).
  - `claude_validate_waterfall_spec.py`: **27 passed, 0 failed** (`S1_EXIT=0`).
  - `patch_and_validate_waterfall_v4_8_17_spec.py --check-only`: **`[PASS]` on all 4 production specs (`pending_changes=0 | errors=0`)** (`S2_EXIT=0`).
- Root SEO framework targeted pytest (`test_seo_tags`, `test_robots_txt`, `test_sitemap_generator`, `test_validation_gates`, `test_cli`, `test_config`): **80 passed in 57.59s** (`EXIT=0`).
- Read-only GCP billing & Cloud Run status check (`2026-12-30T09:55Z`–`10:09Z`):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False\tlegalai` (`EXIT=0`).
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/019071-E81649-38DF9E\tTrue` (`EXIT=0`).
  - `gcloud beta billing accounts describe 019071-E81649-38DF9E --format="value(open,displayName)" --quiet` → `True\t2` (`EXIT=0`).
  - `search-silo-api` (`europe-west2`): `search-silo-api-00049-zlg` (`Ready=True`).
  - `seo-waterfall-v2-runner` (`europe-west2`): `seo-waterfall-v2-runner-00024-2n2` (`100`% traffic).
  - **GCP deployment not run:** staying in local-first PC mode per user's budget-restricted directive; no Cloud Build, Cloud Run deploy, billing change, or paid probe executed without explicit user approval.

## Done Criteria
- [x] Non-global IP literals rejected in `validate_credential_endpoint_url` while preserving loopback allowance.
- [x] Malformed URLs and invalid ports raise clean sanitized `ValueError` without echoing raw input/secrets.
- [x] `web_auth._verify` and `read_session` safely return `None` on non-ASCII cookies, invalid/non-finite/bool `exp`, and non-string/blank `email`.
- [x] New, targeted, full Search Silo (`754` OK), waterfall (`459` passed), contracts (`191` OK, `60/0`), and spec (`27/0`, patcher `0/0`) suites pass.
- [x] Docs (`TASK-138`, `CURRENT_STATUS.md`) updated and scoped files committed locally on `master` (no push).
