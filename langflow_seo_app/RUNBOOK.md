# `langflow_seo_app` Operational Runbook

Operational reference for the standalone 10-flow Langflow `1.14.1` SEO/GEO content generation pipeline, Cloud Run deployment (`langflow-v2` & `seo-langfuse`), Langfuse prompt optimization, and release gates.

---

## 1. Architecture Overview

| Component | Verified Specification |
| --- | --- |
| **Target Runtime** | Langflow `1.14.1` (`00_master_flow_manifest.json`) |
| **Flow Topology** | 10 domain-grouped JSON flows (`langflow_seo_app/flows/01_*.json` – `10_*.json`) |
| **Column Registry** | `60` active columns (`ACTIVE_FIELD_ORDER`) + `236` extended catalog columns (`shared/column_registry.py`) |
| **LLM vs Deterministic** | `44` LLM-backed columns (`ColumnLLMNode` + Flow 05 `SEOQuestionMinerNode`/`DeepFAQAuthorNode`) + `16` deterministic/input columns |
| **Standalone Nodes** | `langflow_seo_app/nodes/*.py` (`9` files incl. `__init__.py`) — **100% stdlib-only** inside Langflow components; zero `langflow_seo_app` or parent-relative imports |
| **Cloud Run: Execution** | `langflow-v2` in project `leadenrich-a2b9d`, region `us-central1` — `https://langflow-v2-lbrrkcqwvq-uc.a.run.app` |
| **Cloud Run: Observability** | `seo-langfuse` in project `leadenrich-a2b9d`, region `europe-west2` — `https://seo-langfuse-lbrrkcqwvq-nw.a.run.app` |
| **Routing Policy** | `langflow_seo_app/config/optimal_routing_policy.json` (`44/44` promoted LLM columns synced as `seo-<FIELD_ID>` with label `production`) |
| **Approved Models** | `deepseek-chat`, `deepseek-reasoner`, `claude-sonnet-5-6`, `claude-opus-5-6` |
| **Blocked Models** | `gemini-3.1-pro-preview`, `gemini-3-flash-preview`, `gemini-2.5-flash`, `claude-haiku-5-5`, and any `*legalai*` / `*sft*` model ID |

### 10 Domain Flows

1. `01_preparation_intake_and_dna` (`10` active / `22` extended) — `BriefIntakeNode` (`Brief_Intake`) -> `L1-905` -> `L1-005` -> `L1-902`
2. `02_research_and_strategy` (`6` active / `32` extended) — `L2-101` .. `L2-904`
3. `03_planning_outline_hero_offer` (`5` active / `33` extended) — `L3-901` .. `L3-905`
4. `04_text_longform_writing` (`11` active / `58` extended) — `L4-301` .. `L4-303`, `L4-901` .. `L4-906`, `L4-908`, `L4-909`
5. `05_faq_deep_seo` (`1` active / `4` extended) — 4-node `L4-907` pipeline (`SectionExtractorNode` -> `SEOQuestionMinerNode` -> `DeepFAQAuthorNode` -> `FAQAnchorGrounderNode`)
6. `06_schema_and_commerce` (`2` active / `5` extended) — `L4_910_Schema_Graph` (`SchemaGraphNode`) -> `L4-911`
7. `07_media_and_images` (`6` active / `34` extended) — `L5-901` .. `L5-906`
8. `08_video_script_and_voice` (`8` active / `12` extended) — `L5-907` .. `L5-914`
9. `09_audit_render_and_publish_gate` (`7` active / `24` extended) — `L6_501_Cross_Section_Audit` -> `L6-515..L6-904` -> `Clean_HTML5_Renderer` -> `L6_502_HTML_Gate` -> `Excel_63Col_Export`
10. `10_expansion_and_repurposing` (`4` active / `12` extended) — `L7-601`, `L7-604`, `L7-608`, `L7-612`

---

## 2. Verified CLI Commands

Run all commands from the repository root (`PYTHONPATH` is handled automatically by each script).

### Build Flow JSONs

```bash
# Regenerate all 10 flows + 00_master_flow_manifest.json
python -u langflow_seo_app/build_langflow_flows.py

# Also emit flows/extended_236/*_catalog.json (236 extended columns)
python -u langflow_seo_app/build_langflow_flows.py --include-extended
```

### Deploy Flows to Cloud Run (`langflow-v2`)

```bash
# Upserts Flows 01..10 via gcloud OIDC + superuser JWT (or LANGFLOW_V2_API_KEY)
python -u langflow_seo_app/deploy_to_langflow_v2.py
```

Optional env overrides: `LANGFLOW_V2_URL`, `LANGFLOW_V2_API_KEY`, `LANGFLOW_V2_SUPERUSER`, `LANGFLOW_V2_SUPERUSER_PASSWORD`.

### Remote Execution Smoke Test

```bash
# Runs live Flow 01 + remote Flow 06 graph check against langflow-v2; writes output/remote_langflow_smoke.json
python -u langflow_seo_app/run_remote_langflow_smoke.py
```

### Remote 10-Flow Chain Execution (`run_remote_langflow_chain.py`)

```bash
# 1) Fast offline-LLM graph dry-run across all 10 flows on langflow-v2 (--dry-run is default)
python -u langflow_seo_app/run_remote_langflow_chain.py --dry-run \
  --output langflow_seo_app/output/dry_chain/report.json \
  --export-dir langflow_seo_app/output/dry_chain/pack

# 2) Full live LLM 10-flow E2E with custom brief JSON (default --timeout 900s per hop)
python -u langflow_seo_app/run_remote_langflow_chain.py --live \
  --brief-json langflow_seo_app/output/live_chain/brief.json \
  --output langflow_seo_app/output/live_chain/report.json \
  --export-dir langflow_seo_app/output/live_chain/pack \
  --timeout 900

# 3) Resume from hop N (1..10) after a transient failure using saved remote_chain_state.json
python -u langflow_seo_app/run_remote_langflow_chain.py --live \
  --resume-from 5 \
  --state-in langflow_seo_app/output/live_chain/remote_chain_state.json \
  --output langflow_seo_app/output/live_chain/report.json \
  --export-dir langflow_seo_app/output/live_chain/pack \
  --timeout 900
```

Other verified flags: `--base-url <URL>`, `--export-pack` (default enabled), `--no-export-pack`, `--preflight`, `--skip-preflight`, `--no-secret-manager`.

### Multi-Arm Optimizer & Prompt Promotion (`langfuse_optimizer.py`)

```bash
# Benchmark candidate models/variants (3-tier scoring; writes output/langfuse_benchmark_leaderboard.json)
python -u langflow_seo_app/langfuse_optimizer.py \
  --fields L4-301,L4-904,L4-907 \
  --models deepseek-chat,deepseek-reasoner \
  --variants baseline,hardened_positive_scope,editorial_precision \
  --snapshot-dir langflow_seo_app/output/live_proof

# Promote winners to optimal_routing_policy.json & sync Langfuse production prompts
python -u langflow_seo_app/langfuse_optimizer.py \
  --fields L4-902,L4-911,L5-905,L5-907,L7-604,L7-612 \
  --models deepseek-chat,deepseek-reasoner \
  --variants field_tailored_v3,anti_invention_v4 \
  --apply-winners --only-if-better
```

Other verified flags: `--no-only-if-better` (force overwrite), `--no-langfuse`.

### Policy Scorecard (`policy_scorecard.py`)

```bash
# Audit optimal_routing_policy.json coverage + live read-only Langfuse prompt sync
python -u langflow_seo_app/policy_scorecard.py --check-langfuse

# Offline / strict min-score JSON check
python -u langflow_seo_app/policy_scorecard.py --no-secret-manager --min-score 0.55 --json
```

Other verified flags: `--policy <PATH>`, `--flows-dir <DIR>`.

### Unified Release Gate (`verify_release.py`)

```bash
# Standard release gate with Langfuse prompt sync + coverage & score floors
python -u langflow_seo_app/verify_release.py \
  --check-langfuse --min-llm-coverage 100 --min-score 0.55

# Strict cross-vendor judge gate (fails exit 1 if any column has same-vendor or unknown judge)
python -u langflow_seo_app/verify_release.py \
  --check-langfuse --min-llm-coverage 100 --min-score 0.55 --require-cross-vendor

# Full gate including E2E report + 7-file deliverable pack validation
python -u langflow_seo_app/verify_release.py \
  --check-langfuse --min-llm-coverage 100 --min-score 0.55 \
  --report-json langflow_seo_app/output/live_chain/report.json \
  --pack-dir langflow_seo_app/output/live_chain/pack
```

Other verified flags: `--policy <PATH>`, `--flows-dir <DIR>`, `--nodes-dir <DIR>`, `--no-secret-manager`, `--json`.

### Cycle 13 Utilities (Preflight, Search Silo Handoff Adapter, Human Review)

#### Zero-Token Preflight Guard (`preflight_check.py`)

```bash
# Validate brief JSON + live provider readiness (DeepSeek balance & seo-langfuse prompt check)
python -u langflow_seo_app/preflight_check.py \
  --brief-json langflow_seo_app/output/live_chain/brief.json \
  --check-providers --json

# Offline brief-only validation (no GCP Secret Manager lookup)
python -u langflow_seo_app/preflight_check.py \
  --brief-json langflow_seo_app/output/live_chain/brief.json \
  --no-secret-manager
```

Verified flags: `--brief-json <PATH>`, `--check-providers`, `--no-secret-manager`, `--base-url <URL>`, `--timeout <SECONDS>`, `--json`. `run_remote_langflow_chain.py` runs preflight automatically on `--live` unless `--skip-preflight` is passed (and supports `--preflight` on `--dry-run`).

#### Search Silo Handoff Adapter (`silo_handoff_adapter.py`)

```bash
# List pages inside a Search Silo handoff-bundle.zip (skips handoff-map.json / content_map.json)
python -u langflow_seo_app/silo_handoff_adapter.py \
  --input path/to/handoff-bundle.zip --list-pages --json

# Convert a specific page (or single page-<id>.json) into a 12-key Brief_Intake JSON
python -u langflow_seo_app/silo_handoff_adapter.py \
  --input path/to/handoff-bundle.zip \
  --page-id services-loft-conversions \
  --webpage-kind main_service_page \
  --output langflow_seo_app/output/live_chain/brief.json --json
```

Verified flags: `--input <PATH>`, `--list-pages`, `--page-id <ID>`, `--webpage-kind <KIND>`, `--brand-name <NAME>`, `--desired-outcome <TEXT>`, `--engagement-flow-rule <TEXT>`, `--form-action-url <URL>`, `--asset-manifest-json <JSON>`, `--output <PATH>`, `--json`.

#### Human-Review Sign-Off & Bundle Export (`human_review.py`)

```bash
# 1) Read-only deliverable pack inspection & SHA-256 checksums
python -u langflow_seo_app/human_review.py inspect-pack \
  --pack-dir langflow_seo_app/output/live_chain/pack \
  --report-json langflow_seo_app/output/live_chain/report.json --json

# 2) Record human approval (writes approval_manifest.json only; optional immutable ZIP bundle)
python -u langflow_seo_app/human_review.py approve \
  --pack-dir langflow_seo_app/output/live_chain/pack \
  --report-json langflow_seo_app/output/live_chain/report.json \
  --approved-by "Reviewer Name" \
  --notes "Verified claims and live intake wiring." \
  --bundle-zip langflow_seo_app/output/live_chain/publish_bundle.zip --json

# 3) Verify approval_manifest.json and byte-for-byte SHA-256 integrity across all 7 pack files
python -u langflow_seo_app/human_review.py verify-approval \
  --pack-dir langflow_seo_app/output/live_chain/pack --json
```

Verified subcommands & flags: `inspect-pack --pack-dir ... [--report-json ...] [--json]`, `approve --pack-dir ... --report-json ... --approved-by ... [--notes ...] [--bundle-zip ...] [--json]`, `verify-approval --pack-dir ... [--json]`.

### Automated Test Suite

```bash
pytest langflow_seo_app/tests -v
```

---

## 3. GCP Secret Manager Bindings (Names Only)

Project: `leadenrich-a2b9d`. Never commit, print, or store secret values on disk.

### Cloud Run `langflow-v2` (`us-central1`)

| Container Env Var | Secret Manager Secret Name (`latest`) |
| --- | --- |
| `LANGFLOW_DATABASE_URL` | `langflow-db-url` |
| `SEARCH_SILO_API_TOKEN` | `seo-silo-api-token` |
| `STATELESS_LLM_PROXY_API_KEY` | `STATELESS_LLM_PROXY_API_KEY` |
| `DEEPSEEK_API_KEY` | `DEEPSEEK_API_KEY` |
| `ANTHROPIC_API_KEY` | `ANTHROPIC_API_KEY` |
| `LANGFUSE_HOST` | `SEO_LANGFUSE_HOST` |
| `LANGFUSE_PUBLIC_KEY` | `SEO_LANGFUSE_PUBLIC_KEY` |
| `LANGFUSE_SECRET_KEY` | `SEO_LANGFUSE_SECRET_KEY` |

### Cloud Run `seo-langfuse` (`europe-west2`)

| Container Env Var | Secret Manager Secret Name (`latest`) |
| --- | --- |
| `DATABASE_URL` | `seo-langfuse-db-dsn` |
| `NEXTAUTH_SECRET` | `SEO_LANGFUSE_NEXTAUTH_SECRET` |
| `SALT` | `SEO_LANGFUSE_SALT` |
| `ENCRYPTION_KEY` | `SEO_LANGFUSE_ENCRYPTION_KEY` |
| `LANGFUSE_INIT_PROJECT_PUBLIC_KEY` | `SEO_LANGFUSE_PUBLIC_KEY` |
| `LANGFUSE_INIT_PROJECT_SECRET_KEY` | `SEO_LANGFUSE_SECRET_KEY` |
| `LANGFUSE_INIT_USER_PASSWORD` | `SEO_LANGFUSE_ADMIN_PASSWORD` |

Local CLIs (`langfuse_optimizer.py`, `policy_scorecard.py`, `verify_release.py`, `preflight_check.py`) hydrate missing env vars **in memory** via `gcloud secrets versions access latest --project=leadenrich-a2b9d` (unless `--no-secret-manager` is passed).

---

## 4. Troubleshooting

- **`b64:` state decoding for Langflow `MultilineInput`**: Langflow `1.14.1` unescapes `\n` and quotes when passing JSON strings into `MultilineInput` tweaks. `run_remote_langflow_chain.py` encodes `upstream_state_json` as `"b64:" + base64(...)`, and entry nodes (`ColumnLLMNode`, `FAQDeepNode`, `SchemaGraphNode`, `CrossSectionAuditNode`) detect the `b64:` prefix and decode UTF-8 before `json.loads(..., strict=False)`. If testing a flow manually via `/api/v1/run/{flow_id}`, always prefix base64 state with `b64:`.
- **`--timeout=900` for long Flow 04/07/08 hops**: Long-form writing (Flow 04, 10 LLM nodes) and media/voice pipelines (Flows 07/08) regularly exceed short HTTP timeouts. `run_remote_langflow_chain.py` defaults to `--timeout 900` (900s/hop), automatically retries transient HTTP `502`/`503`/`504` and `TimeoutError` (`max_retries=2`), and writes `remote_chain_state.json` after each hop so failed runs can resume cleanly with `--resume-from <N> --state-in <path>`.
- **Anthropic billing HTTP `400` fallback & `judge_vendors` reporting**:
  - When Anthropic returns `HTTP 400 Bad Request` (`credit balance is too low`), `ColumnLLMNode._call_llm` and `llm_client` fall back to approved DeepSeek routes (`deepseek-chat` / `deepseek-reasoner`).
  - During `langfuse_optimizer.py` Tier-3 judging, `_call_judge_with_retry` falls back to DeepSeek and records `same_vendor_fallback: true` plus the actual `judge_model` used.
  - `verify_release.py` reports `judge_vendors` (`check_judge_vendors`) on every run: default mode emits `WARN` (non-blocking) listing any same-vendor fields; `--require-cross-vendor` fails (`FAIL`, exit `1`) whenever `same_vendor_count > 0`.
- **8-gram boilerplate self-heal across all `ColumnLLMNode` fields**: `ColumnLLMNode._check_boilerplate_repetition` / `_find_repeated_8grams` scans every markdown part (`L4-901..L4-906`), meta fields (`L4-301..L4-302`), and all extracted JSON/text strings (excluding internal `slot` keys on `L3-905`) for any 8-word sequence occurring `>= 4` times, triggering up to `3` self-heal retries and keeping the lowest-offense candidate.

---

## 5. Human-Review Publish Gate (`L6-502`)

Flow `09_audit_render_and_publish_gate` executes `HTMLGateNode` (`L6_502_HTML_Gate`) after `CrossSectionAuditNode` (`L6-501`), `HTML5RenderNode`, and `audit_html_deliverable`:

- **Clean deliverable** (`L6-501` has zero `FAIL` items and `html_audit.issues == []`): emits `publish_status: "AWAITING_HUMAN_REVIEW"`, `gate_findings: []`, and `human_review: {"required": true, "approved_by": "", "approved_at": ""}`.
- **Failed audit**: emits `publish_status: "BLOCKED"` with populated `gate_findings`.
- **Never auto-publishes**: `verify_release.py --report-json` enforces `l6_502.publish_status == "AWAITING_HUMAN_REVIEW"` and `l6_502.gate_findings == []`.

---

## 6. Current Verified Status Summary

Verified against HEAD in this session:

- **Test Suite (`pytest langflow_seo_app/tests`)**: `148 passed`
- **Routing Policy & Langfuse (`policy_scorecard.py --check-langfuse`)**:
  - `44/44` LLM columns promoted (`100.0%` LLM coverage; `44/60` = `73.33%` total active columns), `0` disqualified
  - Score stats: mean `0.7513`, min `0.572` (`L2-904`), max `0.908` (`L5-904`)
  - Langfuse prompt sync: `44/44` HTTP `200` (`0` missing, `0` errors)
- **Release Gate (`verify_release.py --check-langfuse --min-llm-coverage 100 --min-score 0.55`)**:
  - Verdict: `PASS` (`nodes_purity`: 9 files, 0 offenders; `model_allowlist`: policy + 10 flows, 0 offenders; `prompt_domain_agnostic`: 44 columns, 0 offenders)
  - `judge_vendors`: `WARN` — `38/44 cross-vendor, 6/44 same-vendor: [L4-902, L4-911, L5-905, L5-907, L7-604, L7-612]` (judge split: `claude-sonnet-5-6`=36, `deepseek-chat`=6, `deepseek-reasoner`=2)
  - Strict `--require-cross-vendor`: `FAIL` (exit `1`) on `judge_vendors` until Anthropic credits are restored and those 6 fields are re-judged
- **DeepSeek Balance Probe** (`GET https://api.deepseek.com/user/balance`, zero-token):
  - `is_available: false`, `total_balance: -0.02 USD` (`HTTP 402 Insufficient Balance` on LLM calls)
- **Anthropic Messages API Billing Probe** (`claude-sonnet-5-6`, `max_tokens=1`, in-memory key from Secret Manager):
  - `HTTP 400 Bad Request`: `{"type":"error","error":{"type":"invalid_request_error","message":"Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase credits."},"request_id":"req_011CidEetGBWBh4UjkrmfVez"}`
