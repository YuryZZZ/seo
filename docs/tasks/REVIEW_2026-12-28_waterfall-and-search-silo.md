# Review — SEO Waterfall content OS and Search Silo

**Date:** 2026-12-28
**Scope:** the two production apps in this workspace:
- `waterfall-content-os/waterfall-content-os` (spec + Python Cloud Run runtime + Node/TS scaffold)
- `search-silo` (providers, store, CLI, FastAPI Studio, jobs, brief export, flows)

**Tree reviewed:** working tree at HEAD `c80cace` plus the uncommitted v4.8.11 changes
(`search-silo/search_silo/api.py`, `studio.html`, `providers/ai_gemini.py`, the flow JSON,
`deploy-leadenrich.ps1`, and the waterfall runtime/deploy files).
No application code was modified. No live network calls were made.

**Moving tree:** `search-silo/search_silo/api.py` was updated once during this review
(20:35 UTC) to add model fallback in `generate-silo-page`/`silo-chat`. The auth, popup and
`/oauth/receive` code reviewed here was not changed by that edit; search-silo line numbers are
from the file as of ~20:45 UTC.

## Verification run

| Check | Result |
|---|---|
| `search-silo`: `python -m unittest discover -s tests` | **364 tests, OK** (re-run after the mid-review edit) |
| `waterfall`: `pytest .../test_enterprise_waterfall_v2.py` | **166 passed** |
| `scripts/claude_validate_waterfall_spec.py full_enterprise_waterfall_v4_8_audit_clean.json` | **27 passed, 0 failed** |
| `waterfall-contracts/scripts/validate_contracts.py --spec full_enterprise_waterfall_v4_8_audit_clean.json --contracts waterfall-contracts/contracts` | **60 passed, 0 failed** (validates the contract files, not that the spec embeds them) |
| `python scripts/patch_and_validate_waterfall_v4_8_spec.py --check-only` | **0 pending changes, 0 errors** |
| `python .../run_5agent_prompt_approval.py` (as in Cloud Build) | **60/60 approved in dry-run** |

All findings below were checked in the current files. Findings marked *Suspected* were not
reproduced end-to-end (mostly because they need live Langflow/GCP or a malicious XLSX).

## Verdict

Both apps have real, working engines and their tests are green. Neither is safe to expose as-is.

- **search-silo:** the data collection and brief export are solid, and the previous review's
  fetch/redaction/robots fixes largely hold. But the v4.8.9–v4.8.10 Cloud Run/Studio/secret-vault
  layer was added with a bypassable auth gate, an open sign-in path, reflected/stored XSS, a
  shared-database cross-site leak, and credential-exfiltration routes through the vault.
- **waterfall:** the 60-column spec, validators, deterministic tools and IAM-protected Cloud Run
  service are in good shape. But the search-silo handshake is not wired into the execution path
  at all, and the new GCS state layer is not fail-closed: a transient read/write failure can
  erase prior waves or prior human approvals while the API still reports success. The human-review
  gate can be satisfied by the caller supplying two strings.

| Area | HIGH | MEDIUM | LOW |
|---|---:|---:|---:|
| search-silo | 6 | 5 | 4 |
| waterfall | 4 | 6 | 4 |

## A. search-silo

### HIGH

#### S1. Auth bypass: any caller can spoof the trusted IAP header
- `search_silo/api.py:60-103` (`_iap_email`, `_session_email`, `require_token`)
- `deploy-leadenrich.ps1:181` deploys the API with `--allow-unauthenticated`, no IAP.

`_iap_email()` accepts any `X-Goog-Authenticated-User-Email` header with no JWT/IAP verification,
and `require_token()` returns success whenever that header is present. On a public Cloud Run
service an arbitrary caller can set the header.

**Evidence (TestClient, no token configured):**
```
GET /providers                                      -> 503 API disabled
GET /providers + X-Goog-Authenticated-User-Email    -> 200
GET /silo/providers + same header                   -> 200
```
This also defeats the prior "API disabled without a token" control.

**Fix:** remove raw-header trust; if IAP is intended, verify the signed IAP assertion and enable
IAP; otherwise require the bearer token or the signed session cookie. Add a regression test that
a forged header returns 401/503.

#### S2. Any Google account becomes admin; the OAuth broker return is unsigned
- `search_silo/api.py:67-81, 542-573, 604-634`
- `search_silo/cloud_vault.py:281-320` (`finish_broker_oauth`)
- `deploy-leadenrich.ps1:26, 174`

The new code removed `allowed_emails()` from the session check and always reports
`google_auth_enabled: true`. With `ALLOWED_GOOGLE_EMAILS` unset (the deploy default), **any Google
account can sign in and receive a valid `silo_session`**. The existing test
`tests/test_enterprise_vault_and_multi.py:285-294` explicitly asserts this
("empty allowlist must allow any verified Google email"), so it appears deliberate — confirm this
is really wanted on a public service.

Separately, `/oauth/receive` base64-decodes a caller-supplied payload and stores its
`access_token` without verifying the signed broker state (`_sign_broker_state` is never checked on
return). For `google_search_console` / `google_ads` / `bing` there is no email allowlist check,
and Bing is not validated at all. An unauthenticated caller can overwrite the stored provider
tokens.

**Fix:** require a non-empty allowlist to enable sign-in; verify a broker-signed payload bound to
the initiating browser session; do not write provider tokens without an authenticated caller.

#### S3. Reflected XSS in the OAuth popup
- `search_silo/api.py:513-534` (`_popup_html`, `js_payload = json.dumps(payload)` at 516, injected
  into an inline `<script>` at 527), reached from `api.py:637-647`.

The `error` query parameter of `/oauth/{family}/callback` is embedded in the inline script as
JSON, which does not escape `</script>`.

**Evidence (TestClient):**
```
GET /oauth/google/callback?error=</script><script>alert(1)</script>
-> 403 body contains:  window.opener.postMessage({..., "error": "</script><script>alert(1)</script>"}, ...)
```
Studio stores the API token in `localStorage` (`web/studio.html:180-189`), so a crafted link can
steal it.

**Fix:** escape `<`/`>` (and U+2028/2029) as `\u003c` / `\u003e` in the embedded JSON; add a
restrictive CSP; do not reflect arbitrary provider error text.

#### S4. Cross-site data mixing when one database is shared (the PostgreSQL deployment)
- `search_silo/export_brief.py:77-105, 354-358`
- `search_silo/ai_visibility.py:235-237`
- `search_silo/store.py:351-362` (`latest_snapshot_ids` also includes `site_domain=''` rows)
- `search_silo/jobs.py:374-384`

The new per-site columns are written but not used by several readers: `_choose_country`,
`_serp_state`, `export_briefs`, `citation_report` and `all_keywords` ignore `site_domain`; the
`keywords` table has no site column. SQLite's one-file-per-site default masks this, but Cloud Run
sets `SEARCH_SILO_DB` to one PostgreSQL DSN for every site.

**Evidence (temp SQLite, one file, two Store instances):**
```
Store(path, site_domain="alpha.co.uk"), Store(path, site_domain="bravo.co.uk")
bravo saves SERP for "roofing"
alpha's brief for "roofing" returns bravo's URLs:
  {'google': [{'url': 'https://bravo-rival.example/x', ...}]}
```

**Fix:** thread `site_domain` through every SERP/AI/keyword/owned-data read and write; add site
columns to shared tables or use per-tenant databases; define what happens to legacy unscoped rows.

#### S5. Vault can redirect stored credentials to an attacker-chosen host
- `search_silo/cloud_vault.py:24-43` (mutable `STATELESS_LLM_PROXY_URL`, `LANGFUSE_HOST`)
- `search_silo/fastapi_llm.py:83-88, 193-203`
- `search_silo/langfuse_tracer.py:33-45`

An API caller can set the LLM proxy URL or Langfuse host through `/silo/providers/keys`. Those
values decide where the stored `STATELESS_LLM_PROXY_API_KEY`, `LANGFUSE_PUBLIC_KEY` and
`LANGFUSE_SECRET_KEY` are later sent. A caller does not need to read the secrets to exfiltrate
them. With S1/S2 open, this is reachable unauthenticated.

**Fix:** keep credential destination hosts in trusted configuration, allowlist them, and never
send stored secrets to user-supplied URLs.

#### S6. Vault encryption has a known fallback key and reuses the API token
- `search_silo/cloud_vault.py:77-79` (`_raw_secret` falls back to `search-silo-dev-key`)
- `deploy-leadenrich.ps1:113-115` (`SESSION_SECRET_KEY` and `SEARCH_SILO_API_TOKEN` both map to
  `seo-silo-api-token`)

With no env secret, stored credentials are encrypted under a public constant. In deployment the
same secret is both the bearer token and the credential-encryption key, so a token leak decrypts
every stored provider credential; rotating the token also makes stored credentials unreadable
(`get_secret` swallows the error and returns `None`).

**Fix:** fail closed without a dedicated high-entropy key; use separate signing and encryption
keys; support rotation and surface decrypt failures.

### MEDIUM

#### S7. Stored XSS in Studio from service names in single-quoted handlers
`search_silo/web/studio.html:652, 661` inserts `JSON.stringify(s.service)` and titles into
`onclick='...'`. `JSON.stringify` does not escape `'`, so a service/title containing a quote can
break out of the attribute and add an event handler. The map is persisted and returned by
`/silo/site/.../content-pack`.
**Fix:** remove inline handlers; use `data-*` plus `addEventListener`, or escape for the HTML
attribute context.

#### S8. Deploy defaults now hard-code URLs from another project
`search_silo/deploy-leadenrich.ps1:22-25` defaults `$LangflowUrl`, `$FastapiLlmUrl`,
`$PublicBaseUrl` and `$DefaultLangflowFlowId` to fixed services in other projects (also
`cloud_vault.py:74`, `fastapi_llm.py:24`). The script claims to be env-parameterized; deploying
under another `$Project` still points OAuth callbacks/return URLs (which carry access tokens) and
LLM traffic at those fixed services. **Fix:** require them, derive from the target project, or
fail on project mismatch.

#### S9. Budget guardrail is non-atomic and per user-chosen site
`store.py:474-497` (`check_and_consume_budget`: SELECT, Python check, then upsert — concurrent
requests can all pass the same cap) and `api.py:859-872` (`silo/budgets`/`silo/map` accept an
arbitrary `own_domain`, and caps/databases are keyed by it; a new domain gets fresh caps). No
global spend limit. **Fix:** single conditional UPDATE with
`RETURNING` (or a transaction with row lock), plus a global cap.

#### S10. New outbound HTTP paths follow redirects while carrying credentials
`fastapi_llm.py:115-121, 194-207`; `silo_mapper.py:516-518`; `export_brief.py:301-309`;
`langfuse_tracer.py:33-48`. These call `urllib.request.urlopen` directly instead of the hardened
no-redirect client in `http.py`, while sending Authorization / X-API-Key / Langflow / GCS bearer
headers. A redirect forwards the credential. **Fix:** route through a shared opener that refuses
redirects or re-validates the host per hop.

#### S11. Full sweep is scheduled every 15 minutes by default
`deploy-leadenrich.ps1:17` sets `$Schedule = "*/15 * * * *"`, while the header and README describe
a daily sweep. The job runs every step (research, AI citations, etc.) for every site, so paid
calls multiply roughly 96× if deployed with defaults. `$QueuePollSchedule` is unused. **Fix:**
confirm the intended cadence; make the sweep frequency explicit and separate paid from free steps.

### LOW

- **S12 — flow JSON does not match its description.** `flows/search_silo_2027_content_flow.json`
  is six nodes (ChatInput → Prompt → LanguageModelComponent → ChatOutput plus two notes) with no
  HTTP/Search-Silo API node, yet its description says it "reads persisted site silo map + 2027 GEO
  briefs from the Search Silo Cloud SQL API". The model entry is hard-coded to `gemini-4-neon`
  (Google Generative AI) while the `provider`, `model_name` and `api_key` template fields are
  blank; `trigger_langflow` only sets `model_name`. The API builds the prompt itself, so this may
  still work, but the flow is not what the name says. Verify against live Langflow (*Suspected*
  for runtime failure).
- **S13 — `--poll-queue` queries a table not in the schema.** `jobs.py:436-445` catches all
  exceptions, so it always reports idle. (*Suspected*; low impact.)
- **S14 — Studio stores the machine token in `localStorage`** (`studio.html:180-189`). XSS
  findings S3/S7 become token theft. Prefer an HttpOnly cookie or session-scoped storage.
- **S15 — `_public_base_url` trusts `X-Forwarded-Host`** when `PUBLIC_BASE_URL` is unset
  (`api.py:495-502`), so OAuth redirect/callback URLs can be poisoned in deployments that omit
  the env var.

### Search-silo — still good

- `page_audit.validate_public_url()` and per-redirect-hop validation are present; robots.txt
  failures (unreachable/5xx) fail closed.
- Provider transport still goes through `http.request_json()` with redaction and no redirects;
  the SQL uses bound parameters; domain/DB path validation is in place.
- No live secrets were found in the flow JSON, deploy script or `sites.json` (searched for
  `AIza…`, `sk-…`, `ghp_…`, private keys, bearer tokens).

## B. Waterfall content OS

### HIGH

#### W1. A failed GCS checkpoint read silently erases prior waves and still reports success
- `waterfall_v2_cloudrun_server.py:627-641` (`_read_json_from_gcs` returns `None` for *every* read
  failure), `:1607-1629` (`/v2/jobs/run-wave` treats `None` as "no checkpoint" and calls
  `init_pipeline_state`), `:1661-1665` (overwrites the checkpoint), `:1665` treats
  `upload_bytes_to_gcs`'s `{"status":"dry_run"}` as `checkpoint_saved=True`.
- `assemble_masterpiece_deliverable.py:2299-2351`, `run_wave_orchestrator_job.py:133-143`
  (concurrent retries).

A transient GCS error on wave N makes the server start from an empty state, run only that wave,
and overwrite the checkpoint with the partial state; the remaining waves then run on incomplete
input. Writes have no `ifGenerationMatch`/ETag, and a timeout retry can run a wave concurrently.

**Evidence (imported server, stubbed GCS):** a failed checkpoint read followed by a stage-1 wave
returned `200`, `stage_status=PASS`, `checkpoint_saved=true`, and the checkpoint contained only
`["L1-000"]`.

**Fix:** distinguish 404 from other read errors and fail the wave; never report a dry-run as
saved; use GCS generation preconditions/locks; add failure-path tests.

#### W2. The search-silo research-brief handshake is not wired into execution; both gates are dead code
- `run_enterprise_waterfall_7stage.py:2289-2333` (`load_research_brief`,
  `check_research_brief_gate`), `:2336-2358` (`check_evidence_gate`). Neither has a caller outside
  the tests; the tests call them directly (`tests/test_enterprise_waterfall_v2.py:4696, 4845`).
- `load_research_brief` only accepts a local `Path`; search-silo exports
  `gs://<GCS_BRIEF_BUCKET>/...` (`search_silo/export_brief.py:281-285`).
- `_state_context_maps` (`run_enterprise_waterfall_7stage.py:3861-3881`) and
  `render_dynamic_prompt` never add `initial_inputs` or the brief to the prompt context. The
  production spec only says "Read the row's research_brief"; the actual brief data is absent.
  `render_dynamic_prompt` also tells the model to "infer" pending items.

**Evidence (direct probe):**
```
load_research_brief({"research_brief_path": "gs://example-briefs/site/brief.json"})
  -> {'missing_data': ['research_brief_path not found: gs://...']}
render_dynamic_prompt(L2-102, state with research_brief in initial_inputs)
  -> brief marker not in prompt; "research_brief" not in context names
```
So research columns (L2-101/102/901/902, L3-901/902, L4-910) currently generate from model
knowledge, never emit `INSUFFICIENT_DATA`, and cannot see the brief. The new test only checks
path/SHA pass-through and calls the gate helper directly.

**Fix:** load the brief at run time (support `gs://` with the service account, or require inline
merging), inject it into the prompt context, call the gates before generating/accepting each
gated field, and add an end-to-end test. Restrict the local path loader to an allowed directory —
it currently reads any caller-supplied path.

#### W3. The durable human-review ledger can be truncated on a cold-start read failure and loses approvals across instances
- `waterfall_v2_cloudrun_server.py:2180-2212`

Hydration from GCS happens only when the in-memory list is empty, and read errors are swallowed
(`offline_hydration_failed`); the endpoint then appends and uploads the entire list anyway, with no
generation precondition. With `--max-instances=10`, two instances can each overwrite the other's
approval.

**Evidence (stubbed GCS, empty memory):** a simulated read failure then successful upload returned
`200` and wrote a one-record list containing only the new approval — prior approvals were replaced.

**Fix:** fail the approval when hydration fails; use a transactional store or conditional
read-modify-write with retry on 412; lock within the instance.

#### W4. The human-review gate can be satisfied without a human
- `waterfall_v2_cloudrun_server.py:1918-1958` (`/v2/pre-publish-gate`)
- `assemble_masterpiece_deliverable.py:360-365` (`run_pre_publish_gate` checks that two strings are
  non-empty)
- `waterfall_v2_cloudrun_server.py:2158-2199` (approval endpoint records any `approved_by`)

The gate accepts caller-supplied `human_review.approved_by`/`approved_at` and never looks the
approval up by id; the approval endpoint records any string and does not bind the approval to the
page content or verify that `target_ref` matches. The existing test encodes this bypass
(`tests/test_enterprise_waterfall_v2.py:4677-4691`). Because access is only Cloud Run IAM, the
service's own caller can self-approve.

**Fix:** require an `approval_id` from the ledger, reject client-asserted approver fields, bind
the approval to target + content hash, and verify the caller's principal/role.

### MEDIUM

#### W5. Deployed direct-provider mode bypasses budget isolation; self-check probes are paid and side-effectful
- `cloudbuild.waterfall-v2.yaml:7, 64` sets `LLM_PROXY_URL=direct://in-project`.
- `run_enterprise_waterfall_7stage.py:3695-3697` sends `X-Caller-Service` to providers, but direct
  provider APIs ignore it; there is no local budget/usage accounting.
- `waterfall_v2_cloudrun_server.py:1254-1265` (`/v2/optimize-routing` now auto-runs
  `run_provider_selfcheck()` whenever not dry-run) and `:1095-1101`
  (`GET /v2/provider-circuit-status?probe=1` triggers paid probes and mutates global state).

The spec schedules optimize-routing periodically. At minimum probes should be opt-in and not
triggered by default from a scheduled route or a GET.

#### W6. Direct Anthropic calls silently drop generation settings
`run_enterprise_waterfall_7stage.py:3736-3742` rebuilds the Anthropic payload with only `model`,
`max_tokens`, `messages` (+ `system`), dropping configured `temperature`/`top_p`, and forces
`max_tokens >= 8192` regardless of model limit. Council judges/critics therefore run at the
provider default temperature. **Fix:** preserve temperature/top_p, clamp max_tokens, assert in the
direct-route test.

#### W7. Wave orchestrator ID-token audience comes from a different value than the URL it calls
`run_wave_orchestrator_job.py:26-60` builds the metadata audience from `SEO_WATERFALL_V2_URL`,
while `--base-url` can override the target and the CLI exposes it (`:185`). With `--base-url` and
no env var, the audience is empty; a trailing slash also mismatches → 401. `--defer-media` is
`store_true` with `default=True` (`:194`), so it can never turn deferral off. **Fix:** derive the
audience from the normalized `base_url`; make deferral an explicit boolean.

#### W8. Git HEAD is not self-contained: the runtime imports untracked modules and data
`waterfall_v2_cloudrun_server.py:69-74` imports sibling modules that are untracked
(`assemble_masterpiece_deliverable.py`, `excel_batch_runner.py`, `langfuse_client_v2.py`,
`langfuse_model_optimizer.py`, `multimodal_production_validator.py`, `fish_audio_pack_compiler.py`),
and the runtime loads untracked data files (e.g. `field_library_v2.json`,
`content_type_templates_v2.json`). `git ls-files` lists only 9 scripts under the runtime folder.
Deploying from the local tree works; a clean git checkout/CI cannot import the service. **Fix:**
commit the runtime modules/data and verify a clean checkout passes tests.

#### W9. Node/TS scaffold is stale and unauthenticated
`apps/api/src/app.ts:10` registers open CORS; the API has no auth on state-changing field/job
routes. `packages/db/seeds.sql` seeds the old 192-field `local_service` library; the current spec
is 60 columns and `field_library_v2.json` has 236 entries. `README.md:101` still tells users to
create `contentType: local_service`; `package.json:18` references
`complete_waterfall_field_library.json`. The scaffold cannot represent the current spec without
re-seeding from the Python loader. **Fix:** mark it legacy/remove from docs, or regenerate seeds
and add auth/CORS restrictions if it will ever be exposed.

#### W10. Tests do not exercise the new persistence/gate behavior; the Cloud Build prompt gate is a dry-run
- No tests for `checkpoint_uri`, `checkpoint_saved`, `_read_json_from_gcs` or
  `_write_json_to_gcs`; the cold-start approval test
  (`tests/test_enterprise_waterfall_v2.py:4992-5022`) never mocks GCS and only checks in-memory
  state/hydration strings.
- The caller-service test only checks that source files contain the string `X-Caller-Service`
  (`:5227-5259`).
- Cloud Build runs `run_5agent_prompt_approval.py` without `--live`, which marks **60/60 columns
  approved** in ~50 ms (I ran it). It is not a quality gate.
- The 60-column contract layer is not in the export: the v4.8 spec has 0 `input_contract` entries
  while `full_enterprise_waterfall_v4_7_contracts.json` has 60; the runtime does not enforce
  `input_contract.reads` or `output_schema`. The 60-contract validator passes because it validates
  the separate contract files.

**Fix:** add GCS fake-injection tests (read failure, dry-run write, concurrent writes), test the
gates via the real run loop, and either port the contracts into the exporter/runtime or stop
reporting them as enforced.

### LOW

- **W11 — region/doc drift.** The spec pins `us-central1` (8 places) while Cloud Build deploys to
  `europe-west2`; the bootstrap script says it isolates "BOTH" waterfall and search-silo but only
  builds/deploys waterfall (the search-silo parameters are unused).
- **W12 — hard-coded past dates.** `/v2/jobs/start` and `/v2/jobs/run-wave` default analysis_date
  to `2026-12-27`, `/v2/run-stage` to `2026-12-24`, while `run_pipeline` uses `date.today()`.
  Jobs started without an explicit date get stale update-window tags.
- **W13 — unbounded request body / XLSX parsing.** `waterfall_v2_cloudrun_server.py:2255-2259`
  reads the full `Content-Length` into memory with no cap; `excel_batch_runner.py:418-429`
  decompresses XLSX entries with no size guard and parses XML with `xml.etree.ElementTree`.
  At least an authenticated memory-exhaustion vector; XML-entity behaviour is *Suspected*.
- **W14 — prompt approval is advisory.** The generation path never consults the five-agent /
  prompt-approval status; approvals and Langfuse labels appear advisory. Confirm whether a prompt
  gate is intended.

### Waterfall — still good

- The 60-column spec and runtime `field_library_v2.json` agree on all 60 IDs, names, stages and
  `depends_on`; the independent validators pass; the spec is acyclic and passes the 27 structural
  checks.
- The 14 active deterministic-tool fields all execute through `execute_deterministic_tool_node`
  (no placeholder fallback).
- Cloud Run uses `--no-allow-unauthenticated` and Secret Manager bindings; no provider keys or
  `.env` files are committed.
- Fallback-chain and circuit-breaker logic is more complete than typical; the dry-run
  deterministic path is covered.

## C. What the previous handoff claimed vs what the code does

`docs/tasks/CLAUDE_CONTRACTS_HANDOFF.md` asked for:
1. fresh export passing both validators — **validator runs pass, but the export does not include
   the contracts** (0 `input_contract`), so this is only formally true;
2. runtime prompts built from `input_contract.reads` only, output validated against
   `output_contract.json_schema`, columns stopped on missing required reads — **not done**; the
   runtime still renders the old permissive `{{row.*}}` prompts and has no contract enforcement;
3. runtime gates — L6-502 and L4-904 partially present, research gate **not called**; L4-909
   deterministic confirmed; L1-000 passthrough partially present.

So the structural validators are green while the behavior they were meant to guarantee
(no fabrication, INSUFFICIENT_INPUT on missing data, research-backed columns) is not enforced in
the live runtime.

## D. Recommended order of work

1. **search-silo auth first.** Remove the spoofable `X-Goog-Authenticated-User-Email` trust,
   re-enable a non-empty email allowlist, sign/verify the OAuth broker return, then rotate the API
   token and any secrets that could have been exposed. Add an auth-bypass regression test.
2. **Stop cross-site leakage.** Filter every SERP/AI/keyword/owned query by site (or use a
   database per tenant) before using the shared PostgreSQL DSN in production.
3. **Wire the research brief into waterfall.** Download `gs://` briefs, inject into context, call
   both gates in the real run loop, and add an end-to-end test with a real brief.
4. **Make GCS state fail-closed.** Differentiate 404 from errors, never count dry-run as saved,
   use conditional writes/locks, and fix approval-ledger hydration.
5. **Make the human gate real.** Approval id + content hash + distinct human principal; the gate
   must look the approval up, not trust two strings.
6. **Control spend.** Keep the budget-enforcing proxy in the path or add local caps; make
   self-checks opt-in and not triggered by scheduled routes/GET.
7. **Clean up.** Commit the runtime modules/data, fix region and bootstrap docs, mark or retire
   the stale Node/TS scaffold, and decide whether the 60 contracts are enforced or just intended.

## Appendix — reproductions

```python
# S1: forged IAP header bypasses auth (no token configured)
from fastapi.testclient import TestClient
from search_silo import api
c = TestClient(api.app)
c.get("/providers",
      headers={"X-Goog-Authenticated-User-Email": "accounts.google.com:attacker@example.com"})
# -> 200

# S3: reflected XSS in popup
c.get("/oauth/google/callback", params={"error": "</script><script>alert(1)</script>"})
# body contains raw "</script><script>alert(1)</script>" inside the inline script

# S4: cross-site SERP leak (temp SQLite, shared file, two site_domain values)
a = Store(db, site_domain="alpha.co.uk")
b = Store(db, site_domain="bravo.co.uk")
b.save_serp(SerpResponse(engine="google", provider="serper", query="roofing",
                         items=[SerpItem(1, "Bravo", "https://bravo-rival.example/x")]), "gb")
export_brief.keyword_brief(a, "roofing", "alpha.co.uk")["serp"]["engines"]
# -> {'google': [{'position': 1, 'url': 'https://bravo-rival.example/x', ...}]}

# W2: brief path and prompt gap
load_research_brief({"research_brief_path": "gs://example-briefs/site/brief.json"})
# -> {'missing_data': ['research_brief_path not found: gs://...']}
# and render_dynamic_prompt(L2-102, state) omits the brief entirely
```
