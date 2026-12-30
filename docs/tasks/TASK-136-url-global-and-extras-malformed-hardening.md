# TASK-136: Reject non-global resolved IPs in URL validation and tolerate malformed extras_json in brief export

- **Status**: DONE (live deployment blocked by closed GCP billing account)
- **Phase**: VALIDATED
- **Priority**: HIGH
- **Created**: 2026-12-30T02:22:00Z
- **Skill**: orchestrator-loop

## Goal
Close the two deferred gaps from TASK-135: (1) `page_audit.validate_public_url` must reject resolved addresses that are not globally routable (e.g. CGNAT `100.64.0.0/10`, benchmarking `198.18.0.0/15`, documentation `192.0.2.0/24`/`2001:db8::/32`) while keeping public addresses allowed; (2) `export_brief._merge_extras` must degrade safely (returning `[]` or skipping malformed engine rows) when stored `extras_json` is malformed JSON, non-dict JSON, or carries non-list values, instead of raising `JSONDecodeError`/`AttributeError` or splitting strings into characters, while preserving valid merge order and case-insensitive deduplication.

## Gap found (probes 2026-12-30T02:22Z–02:23Z)
- Pre-fix probe reproduced:
  1. `ipaddress.ip_address('100.64.0.1')` reported `is_private=False is_loopback=False is_link_local=False is_reserved=False is_multicast=False is_unspecified=False is_global=False`; `validate_public_url('http://100.64.0.1/')` returned `ALLOWED (BUG)` (`93.184.216.34` returned `ALLOWED None`).
  2. `export_brief._merge_extras` on `'not-json'` raised `JSONDecodeError: Expecting value: line 1 column 1 (char 0)`; on `'[]'`, `'null'`, `'"str"'` raised `AttributeError: 'list'/'NoneType'/'str' object has no attribute 'get'`; on `'{"people_also_ask": "bad"}'` iterated the string and returned `['b', 'a', 'd']`; `None -> []` and `'{}' -> []`.
- Post-fix probe (2026-12-30T02:23:31Z, exit 0): `100.64.0.1`, `198.18.0.1`, `192.0.2.1`, `2001:db8::1` all `BLOCKED UnsafeUrl`; `93.184.216.34` `ALLOWED None`; `extras 'not-json' -> []`, `'[]' -> []`, `'null' -> []`, `'"str"' -> []`, `'{"people_also_ask": "bad"}' -> []`; mixed valid/malformed engines `-> ['B']`.

## Steps
1. `search-silo/search_silo/page_audit.py`:
   - In `validate_public_url`, add `or not ip.is_global` to the unsafe resolved-IP condition (alongside private/loopback/link-local/reserved/multicast/unspecified), rejecting CGNAT, benchmarking, documentation, and other non-global ranges with `UnsafeUrl` while public addresses remain allowed.
2. `search-silo/search_silo/export_brief.py`:
   - In `_merge_extras`, read `raw = ok[engine].get("extras_json")`; wrap `json.loads(raw or "{}")` in `try/except (TypeError, ValueError): continue`; skip non-dict payloads; skip values whose `extras.get(key)` is not a `list`; keep sorted engine order, `_item_text`, case-insensitive dedupe, and order.
3. Add `search-silo/tests/test_url_global_and_extras_malformed.py` with 8 tests (`TestPublicUrlGlobalAddresses` 4, `TestMergeExtrasMalformedJson` 4).

## Non-goals
- No changes to OAuth/vault, studio UI, API routes, waterfall runtime, contracts, billing, deploy, or paid probes.
- No change to valid `extras_json` output ordering/dedupe or public-URL allow paths.

## Verification
- New tests: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests -p "test_url_global_and_extras_malformed.py" -v`
- Targeted Search Silo regressions: `Push-Location search-silo/tests; $env:PYTHONPATH='..'; python -m unittest test_security test_hydrogen_regressions test_export_brief test_site_audit test_lows test_jobs test_security_vault_net -v`
- Full Search Silo suite: `$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`
- Full waterfall gate, contracts, and spec validators.
- Read-only billing / Cloud Run re-check (`gcloud`).

### Observed Results
- New tests: `test_url_global_and_extras_malformed.py` **Ran 8 tests in 0.001s — OK** (`EXIT=0`).
- Targeted regressions (7 files): **Ran 128 tests in 10.432s — OK** (`EXIT=0`; known stderr log noise `Rejected untrusted Langfuse host...`, `Vault credential decryption failed (InvalidToken)`, `ResourceWarning`).
- Full Search Silo suite (`$env:PYTHONPATH='search-silo'; python -m unittest discover -s search-silo/tests`): **Ran 739 tests in 57.389s — OK** (`EXIT=0`; 731 baseline + 8 new).
- Full waterfall gate (`python -m pytest waterfall-content-os/waterfall-content-os/tests -q`): **398 passed in 52.80s** (`EXIT_W=0`).
- Contracts (from `waterfall-contracts`): `python -m unittest discover -s tests` → **Ran 191 tests in 2.384s — OK (skipped=1)** (`EXIT_C1=0`); `python scripts/validate_contracts.py --spec ../full_enterprise_waterfall_v4_8_audit_clean.json --contracts contracts --brief spec/BRIEF_FIELDS.md` → **60 passed, 0 failed** (`EXIT_C2=0`).
- Spec validators (repo root): `python scripts/claude_validate_waterfall_spec.py full_enterprise_waterfall_v4_8_audit_clean.json` → **27 passed, 0 failed** (`EXIT_S1=0`); `python scripts/patch_and_validate_waterfall_v4_8_17_spec.py --check-only` → `[PASS]` all 4 production specs, `pending_changes=0 | errors=0` (`EXIT_S2=0`). (Earlier attempt was interrupted by a server restart / transient Windows resource errors; the final run above succeeded.)
- Read-only billing / Cloud Run re-check (2026-12-30T02:27:43Z–02:28:01Z):
  - `gcloud beta billing accounts describe 015094-392C87-F3FF6E --format="value(open,displayName)" --quiet` → `False\tlegalai` (`BILLING_EXIT=0`)
  - `gcloud beta billing projects describe leadenrich-a2b9d --format="value(billingAccountName,billingEnabled)" --quiet` → `billingAccounts/015094-392C87-F3FF6E\tTrue` (`BPROJ_EXIT=0`)
  - `gcloud run services describe search-silo-api --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.conditions[0].status,status.conditions[0].message)" --quiet` → `search-silo-api\tsearch-silo-api-00049-zlg\tTrue\t` (`RUN1_EXIT=0`)
  - `gcloud run services describe seo-waterfall-v2-runner --project=leadenrich-a2b9d --region=europe-west2 --format="value(metadata.name,status.latestReadyRevisionName,status.traffic[0].percent)" --quiet` → `seo-waterfall-v2-runner\tseo-waterfall-v2-runner-00024-2n2\t100` (`RUN2_EXIT=0`)
  - **Deployment BLOCKED:** linked billing account `015094-392C87-F3FF6E` is closed (`open=False`); no billing relink, Cloud Build, deploy, or paid probe was run. Live revisions remain `search-silo-api-00049-zlg` and `seo-waterfall-v2-runner-00024-2n2`, which predate TASK-136.

## Done Criteria
- [x] `validate_public_url` rejects non-global resolved addresses (`100.64.0.1`, `198.18.0.1`, `192.0.2.1`, `2001:db8::1`) while allowing public `93.184.216.34`.
- [x] `_merge_extras` tolerates malformed JSON, non-dict JSON, and non-list values without raising or splitting strings, preserving valid merge/dedupe order.
- [x] New, targeted, full waterfall/contract/spec checks pass.
- [x] Docs (`CURRENT_STATUS.md`, task file) updated with evidence and deployment blocker.
- [x] Live deployment / live revision verified or exact billing blocker recorded — **BLOCKED** by closed billing account `015094-392C87-F3FF6E` (`open=False`).
