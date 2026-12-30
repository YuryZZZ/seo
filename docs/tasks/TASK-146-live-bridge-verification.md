# TASK-146 — Live 3-Service Local E2E Bridge Verification Notes

- **Status:** COMPLETED (verified locally 2026-12-30T11:43:34Z)
- **Date:** 2026-12-30
- **Owner:** `neon-3` (Cross-App Local E2E Bridge Verification & Task Doc)
- **Companion Task Doc:** [TASK-146-cross-app-local-e2e-bridge.md](./TASK-146-cross-app-local-e2e-bridge.md) — primary TASK-146 implementation doc (already committed on `master` as `b1950b8`); this file is the companion independent live-bridge verification record.

---

## 1. Scope — 3-App Local E2E Bridge Dataflow

Verifies the complete local-only SEO/GEO workflow across all 3 applications with **zero GCP**, **zero paid APIs**, and **zero external network calls**:

1. **Step 1 — Search Silo Studio (`step1_search_silo_brief`):**
   - Creates an isolated SQLite `search_silo.store.Store` inside the runtime/temp directory.
   - Seeds deterministic synthetic demo rows for Costs & Contracts (`costs-and-contracts-30591337479.europe-west2.run.app`, keyword `construction contract adjudication uk`, country `gb`) **only when empty** (idempotent: re-running against an already-populated DB sets `seeded=False`, `already_populated=True`).
   - Exports a Research Brief JSON via `search_silo.export_brief.export_briefs(...)`, validates it against `search-silo/docs/brief.schema.json` using stdlib-only checks (`missing_keys=[]`, `extra_keys=[]`), verifies full `data_completeness` (`serp`, `competitor_pages`, `owned_metrics`, `ai_citations` all `True`), and verifies canonical SHA-256 (`sha256_verified=True`).
2. **Step 2 — Waterfall Content OS v2 Local (`step2_waterfall_generate`):**
   - Dispatches `POST /v2/generate-masterpiece` via `waterfall-content-os/waterfall-content-os/scripts/run_local_waterfall_server.py` (`dispatch_local_request`) with `dry_run=True`, `defer_media=True`, `save_local=True`, `upload_gcs=False`, `use_adaptive_routing=False`, `use_council_deliberation=False`, and isolated `LocalStateStore`.
   - Passes `initial_inputs.research_brief_path` and `initial_inputs.research_brief_sha256` from Step 1 (with `WATERFALL_BRIEF_BASE_DIR` scoped to the exported briefs directory).
   - Confirms HTTP 200, `research_brief_loaded=True`, `research_brief_freshness.status="FRESH"`, non-empty `masterpiece_page_ssr_html` and `masterpiece_page_md`, and persisted files on disk (`masterpiece_page.html`, `masterpiece_page.md`, `deliverable_manifest.json`) plus `GET /v2/published-artifacts` reporting `published_artifact_count >= 3`.
3. **Step 3 — Root SEO/GEO Framework Validation (`step3_root_seo_validation`):**
   - Parses SEO signals (title, meta description, canonical URL, H2s, JSON-LD, images, visible text) from the generated SSR HTML via stdlib `HTMLParser`.
   - Invokes `src.api.main:app` in-process via FastAPI `TestClient` backed by an isolated `SQLiteJobStore` across:
     - `GET /health`
     - `POST /api/v1/validation/audit`
     - `POST /api/v1/geo-optimizer/audit`
     - `POST /api/v1/audit/content`

---

## 2. Synthetic Demo Labeling (`synthetic_demo=True`)

- Every seeded SERP response, audit record, AI answer fixture, seed summary, Stage 1 output, Waterfall `initial_inputs`, and top-level bridge report explicitly carries `"synthetic_demo": true` (and `"demo_note": "Deterministic local E2E bridge fixture (not live crawl data)."` on audit fixtures; provider `"synthetic_demo"` on SERP/AI rows).
- Demo domain/competitor URLs use `.demo.invalid` (`uk-construction-law.demo.invalid`, `jct-nec-advisory.demo.invalid`) so synthetic fixtures can never be confused with live crawled data.

---

## 3. Zero GCP & Zero Paid API Environment Blocklist

Both `scripts/run_local_stack.py` (`BLOCKED_CLOUD_AND_PAID_ENV_VARS`, 51 keys) and `scripts/local_bridge_e2e.py` (`BRIDGE_BLOCKED_ENV_VARS`, extending `BLOCKED_CLOUD_AND_PAID_ENV_VARS` with 7 additional keys) strip cloud, remote DB, OAuth broker, observability, and paid LLM/SERP credentials via `_scoped_environ(...)` before every stage and restore `os.environ` in `finally`:

- **Base blocklist (`scripts/run_local_stack.py::BLOCKED_CLOUD_AND_PAID_ENV_VARS`):**
  `GCP_PROJECT`, `GOOGLE_CLOUD_PROJECT`, `PROJECT_ID`, `VERTEX_PROJECT`, `VERTEX_LOCATION`, `GOOGLE_APPLICATION_CREDENTIALS`, `GCP_ACCESS_TOKEN`, `CLOUDSDK_AUTH_ACCESS_TOKEN`, `CLOUDSDK_AUTH_ACCESS_TOKEN_FILE`, `K_SERVICE`, `K_REVISION`, `CLOUD_RUN_JOB`, `DATABASE_URL`, `WATERFALL_GCS_BUCKET`, `WATERFALL_REQUIRE_DURABLE_LEDGER`, `WATERFALL_REQUIRE_LEDGER_APPROVAL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`, `LANGFUSE_BASE_URL`, `SEO_LANGFUSE_PUBLIC_KEY`, `SEO_LANGFUSE_SECRET_KEY`, `SEO_LANGFUSE_HOST`, `SEO_LANGFUSE_BASE_URL`, `LANGFLOW_URL`, `DEFAULT_LANGFLOW_FLOW_ID`, `STATELESS_LLM_PROXY_API_KEY`, `STATELESS_LLM_PROXY_URL`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `PERPLEXITY_API_KEY`, `SERPER_API_KEY`, `SERPAPI_KEY`, `BRAVE_SEARCH_API_KEY`, `GOOGLE_API_KEY`, `DATAFORSEO_LOGIN`, `DATAFORSEO_PASSWORD`, `OPEN_PAGERANK_API_KEY`, `BING_WEBMASTER_API_KEY`, `GOOGLE_ADS_DEVELOPER_TOKEN`, `GOOGLE_ADS_CUSTOMER_ID`, `GOOGLE_ADS_LOGIN_CUSTOMER_ID`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `BING_CLIENT_ID`, `BING_CLIENT_SECRET`, `OAUTH_BROKER_URL`, `OAUTH_BROKER_BASE_URL`, `GCS_BRIEF_BUCKET`, `GCS_BRIEF_UPLOAD`.
- **Bridge additions (`scripts/local_bridge_e2e.py::BRIDGE_BLOCKED_ENV_VARS`):**
  `GCS_ASSETS_BUCKET`, `SEO_WATERFALL_STATE_GCS_BUCKET`, `GCS_ACCESS_TOKEN`, `GOOGLE_OAUTH_ACCESS_TOKEN`, `SEARCH_SILO_ENV_FILE` (plus `GCS_BRIEF_BUCKET`, `GCS_BRIEF_UPLOAD` deduplicated).
- `tests/test_local_bridge_e2e.py::TestLocalBridgeE2E::test_full_3app_local_e2e_bridge_zero_gcp_and_persisted_artifacts` injects poisoned GCP/GCS/LLM/SERP/Langfuse env vars and asserts both `rc == 0` and zero secret leakage in stdout.

---

## 4. Verification Commands & Exact Results

### 4.1 Bridge Regression Suite — PASS
- **Command:** `python -m pytest tests/test_local_bridge_e2e.py -q`
- **Exit code:** `0`
- **Exact result:** `5 passed in 243.90s (0:04:03)`

### 4.2 Unified Local Stack `--help` & `--check --bridge-check --json` — PASS
- **Command:** `python scripts/run_local_stack.py --help`
- **Exit code:** `0` (confirmed `--check`, `--serve`, `--status`, `--json`, `--bridge-check`, `--host`, `--root-port`, `--search-silo-port`, `--waterfall-port`, `--runtime-dir`, `--timeout`)
- **Command:** `python scripts/run_local_stack.py --check --bridge-check --json`
- **Exit code:** `0` (`timestamp_utc: "2026-12-30T11:42:52.359343Z"`, `elapsed_ms: 325123.7`)
- **Verified payload highlights:**
  - Top-level: `mode: "check"`, `status: "ok"`, `all_ok: true`, `zero_gcp: true`, `bridge_check: true`
  - Services:
    - `root_seo_api`: `ok: true`, `/health` 200 (`healthy`), `/ready` 200 (`ready`), `/openapi.json` 200 (`route_count: 203`), `job_store_backend: "sqlite"`, `zero_gcp: true`
    - `search_silo_studio`: `ok: true`, `/health` 200, studio HTML 200 (`59872` bytes, `has_preset_preload: true`), `/ui/config` 200 (`standard: "SEO-GEO-2027"`, `zero_gcp_project: true`), Costs & Contracts `/developments` (`roadmap_steps: 8`, `documented_artifacts: 11`) & `/content-pack` 200
    - `waterfall_v2_runner`: `ok: true` (`LocalStateStore`, `runtime_mode: "local"`, `zero_gcp: true`)
  - `bridge_e2e`:
    - `step1_search_silo_brief`: `ok: true`, `sha256_verified: true`, `research_brief_sha256: "3bd5c6c0731fcc30a856f5db343ac9fe4f4f1d3e503b117872ad22eee3ad314b"`, `schema_validation.ok: true` (`missing_keys: []`, `extra_keys: []`), `data_completeness: {ai_citations: true, competitor_pages: true, owned_metrics: true, serp: true}`
    - `step2_waterfall_generate`: `ok: true`, `http_status: 200`, `dry_run: true`, `defer_media: true`, `pipeline_status: "PASS"`, `research_brief_loaded: true`, `research_brief_freshness.status: "FRESH"`, `ssr_html_bytes: 45463`, `markdown_bytes: 37103`, `masterpiece_score: {composite_score: 100.0, tier: "MASTERPIECE", scoring_mode: "content_first_deferred_media"}`, `persisted_files_verified: ["masterpiece_page.html", "masterpiece_page.md", "deliverable_manifest.json"]`, `published_artifact_count: 5`
    - `step3_root_seo_validation`: `ok: true`, `/health` 200 (`healthy`), `/api/v1/validation/audit` 200 (`seo_quality_score: 82.5`, `total_gates_evaluated: 12`, `gates_passed: 10`, `gates_warning: 1`, `gates_failed: 1`), `/api/v1/geo-optimizer/audit` 200 (`composite_geo_score: 78.4`, `bluf_score: 80.0`, `structural_extractability_score: 50.0`, `information_gain_grade: "exceptional"`, `total_word_count: 4885`), `/api/v1/audit/content` 200 (`overall_score: 68.1`, `grade: "D"`, `word_count: 5086`, `on_page_seo: 79.0`, `geo_readiness: 38.0`, `technical_schema: 85.0`)

### 4.3 Adjacent Suite Check (`tests/test_local_framework_hardening.py`) — 2 Pre-Existing Failures Outside TASK-146 Verification Scope
- **Command:** `python -m pytest tests/test_local_framework_hardening.py -q`
- **Exit code:** `1`
- **Exact result:** `2 failed, 9 passed in 487.20s (0:08:07)`
- **Targeted re-run:** `python -m pytest tests/test_local_framework_hardening.py -k sitemap -q` -> exit `1` (`2 failed, 9 deselected in 397.25s (0:06:37)`)
- **Verbatim failures (in `tests/test_local_framework_hardening.py` / `seo_cli.py`, outside owned TASK-146 verification files):**
  - `FAILED tests/test_local_framework_hardening.py::TestSEOCliLocalCommands::test_sitemap_command_outputs_valid_xml`
    `E   subprocess.TimeoutExpired: Command '['C:\\Python312\\python.exe', 'seo_cli.py', 'sitemap', 'https://example.com']' timed out after 30 seconds`
  - `FAILED tests/test_local_framework_hardening.py::TestSEOCliLocalCommands::test_sitemap_command_writes_output_file`
    `E   subprocess.TimeoutExpired: Command '['C:\\Python312\\python.exe', 'seo_cli.py', 'sitemap', 'https://example.com', '--output', 'C:\\temp\\pytest-hd\\pytest-of-yuryz\\pytest-8365\\test_sitemap_command_writes_ou0\\sitemap.xml']' timed out after 30 seconds`

---

## 5. Files

- **Created:** `docs/tasks/TASK-146-live-bridge-verification.md`
- **Verified (no code modifications needed):**
  - `scripts/local_bridge_e2e.py`
  - `tests/test_local_bridge_e2e.py`
  - `scripts/run_local_stack.py`
