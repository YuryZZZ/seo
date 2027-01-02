# Waterfall Content OS — Local PC Quickstart (Zero GCP Spend)

Run the full 60-column `L1`–`L7` Enterprise Waterfall pipeline, Local Studio UI (`v2.5.0`), Search Silo (`:8081`) 6-tool bridge, FastAPI Proxy (`stateless-llm-proxy` with 21 frontier models including Qwen Token Plan), single/batch CLI generator, draft-safe CMS & Site Release Pack exporter, draft-only CMS pusher (`local_cms_pusher.py`), 4-archetype quality benchmark, and both local Langflow v2 graph executors **100% locally on your Windows PC** with Python 3 standard library only and **zero GCP / Cloud Run / GCS spend**.

---

## 1. Prerequisites

- **Python 3.10+** on `PATH` (`python --version`)
- **PowerShell 7+ (`pwsh`)** or Windows PowerShell for the 1-click stack launcher
- **Zero pip installs required** for the local server, CLI, batch runner, CMS exporter/pusher, benchmark, and Langflow local graph executors
- Repo directory:
  ```powershell
  cd D:\GitHub\Websites\seo\waterfall-content-os\waterfall-content-os
  ```

---

## 2. One-Click Unified Local Stack (`Start-FullSeoLocalStack.ps1`)

Start **Search Silo (`127.0.0.1:8081`)** + **Waterfall Content Studio `v2.5.0` (`127.0.0.1:8088`)** together in one command:

```powershell
# Start Search Silo (:8081) + Waterfall Studio (:8088) and open browser
.\Start-FullSeoLocalStack.ps1 -OpenBrowser

# Check live status of both services + /v2/silo/status
.\Start-FullSeoLocalStack.ps1 -Status

# Restart or stop both local services cleanly
.\Start-FullSeoLocalStack.ps1 -Restart
.\Start-FullSeoLocalStack.ps1 -Stop

# Custom ports
.\Start-FullSeoLocalStack.ps1 -SiloPort 8081 -StudioPort 8088 -OpenBrowser
```

`Start-FullSeoLocalStack.ps1` automatically:
1. Ensures `SEARCH_SILO_API_TOKEN` exists in `.env.local` (generating a secure random 32-byte hex token locally if missing, without ever printing it to stdout/logs).
2. Starts Search Silo (`127.0.0.1:8081`) with that shared `SEARCH_SILO_API_TOKEN`.
3. Starts Waterfall Local Server (`scripts/run_local_waterfall_server.py` on `127.0.0.1:8088`), which loads `.env.local` automatically.
4. Polls `http://127.0.0.1:8081/health`, `http://127.0.0.1:8088/health`, and `http://127.0.0.1:8088/v2/silo/status` until ready.

### Standalone Studio Launch (Without Search Silo)
```powershell
.\Start-WaterfallLocalStudio.ps1 -OpenBrowser
.\Start-WaterfallLocalStudio.ps1 -Port 8088 -OpenBrowser -GenerateDemo -RunBenchmark
# Or directly:
python scripts/run_local_waterfall_server.py --host 127.0.0.1 --port 8088
```

All checkpoints, human-review approval ledgers, and published deliverables are stored locally under `data/local_state/` (configurable via `--state-dir` or `WATERFALL_LOCAL_STATE_DIR`).

---

## 3. `.env.local.example` -> `.env.local`, FastAPI Proxy & Qwen Token Plan

Without any API key, use `--dry-run` (CLI/graphs) or `dry_run: true` (Studio) for instant deterministic offline synthesis and full 60-column validation.

For live prose generation on your PC, copy `.env.local.example` to `.env.local` in the repo root (git-ignored, loaded automatically on startup by `scripts/local_env_loader.py` without overwriting shell env vars and with strict secret redaction):

```powershell
Copy-Item .env.local.example .env.local
```

Key settings in `.env.local.example`:
- **FastAPI Proxy (`stateless-llm-proxy`, 21 frontier models)**:
  - `STATELESS_LLM_PROXY_URL=https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1`
  - `STATELESS_LLM_PROXY_API_KEY=`
- **Qwen Token Plan & Direct Provider Keys**:
  - `QWEN_TOKEN_PLAN_API_KEY=`
  - `DEEPSEEK_API_KEY=` (plus optional `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `ZAI_API_KEY`, `QWEN_API_KEY`, `OLLAMA_BASE_URL`)
- **Search Silo (`:8081` or Live Cloud Run) Bridge**:
  - `SEARCH_SILO_URL=http://127.0.0.1:8081` (optional live `redbuilt-websites` Cloud Run API, GZip-enabled: `SEARCH_SILO_URL=https://search-silo-api-236059093063.europe-west2.run.app`)
  - `SEARCH_SILO_API_TOKEN=`
- **Local State & Draft-Only CMS Targets**:
  - `WATERFALL_LOCAL_STATE_DIR=data/local_state`
  - WordPress: `WP_SITE_URL`, `WP_USER`, `WP_APP_PASSWORD`
  - Webflow: `WEBFLOW_API_TOKEN`, `WEBFLOW_COLLECTION_ID`
  - Shopify: `SHOPIFY_STORE_DOMAIN`, `SHOPIFY_ADMIN_TOKEN`, `SHOPIFY_BLOG_ID`

Verify redacted runtime status, detected providers, and the 21-model catalog (raw keys are never returned):
- `GET http://127.0.0.1:8088/v2/local-config`
- `GET http://127.0.0.1:8088/v2/local-providers`
- `GET http://127.0.0.1:8088/v2/local-models`

---

## 4. Search Silo (`:8081`) 6-Tool Bridge (`/v2/silo/*`)

Waterfall Local Server (`:8088`) exposes all 6 Search Silo (`:8081`) tools via `scripts/local_search_silo_bridge.py`:

| Method & Route | Upstream Search Silo (`:8081`) | Purpose |
|---|---|---|
| `GET /v2/silo/status` | `:8081/health` + `:8081/providers` | Live Search Silo health & provider readiness |
| `POST /v2/silo/brief` | `:8081/brief` | Research brief + saves JSON & SHA-256 |
| `POST /v2/silo/serp` | `:8081/serp` | Live SERP snapshot (`q`, `country`, `engines`, `own_domain`) |
| `POST /v2/silo/site-audit` | `:8081/site-audit` | Site crawl/audit summary (`site`, `limit`, `own_domain`) |
| `POST /v2/silo/geo2027` | `:8081/geo/2027` | GEO 2027 & AI citation visibility (`own_domain`, `keyword`, `country`, `top_n`) |
| `POST /v2/silo/content-pack` | `:8081/silo/site/{own_domain}/content-pack` | Site content pack for `own_domain` |
| `GET /v2/handoff/map` | `:8081/silo/site/{own_domain}/handoff-map` | Read-only ordered handoff map (`?domain=<own_domain>[&priority=high\|medium\|low]`) |
| `GET /v2/handoff/page` | `:8081/silo/site/{own_domain}/handoff-pages/{page_id}` | Read-only single handoff page (`?domain=<own_domain>&page_id=<id>`), preserving `user_input` & `research_brief` verbatim |
| `GET /v2/handoff/bundle.zip` | `:8081/silo/site/{own_domain}/handoff-bundle.zip` | Read-only ZIP archive of all Search Silo handoff files (`?domain=<own_domain>[&country=<code>]`, emits `X-Handoff-Total-Pages`; exposed in both Local & Cloud Run Waterfall servers) |

When `SEARCH_SILO_URL=https://search-silo-api-236059093063.europe-west2.run.app` (live `redbuilt-websites` Cloud Run API, GZip-enabled) is configured instead of `http://127.0.0.1:8081`, the same `/v2/silo/*` and `/v2/handoff/*` bridge routes target the live Cloud Run service.

---

## 5. Waterfall Content Studio UI (`v2.5.0`) & Core Endpoints

Open `http://127.0.0.1:8088/v2/studio` (press `Ctrl+Enter` in the brief form to run generation):
- **Search Silo (`:8081`) Status Pill (`#silo_header_badge`)**: Live status badge in the Studio header updated via `GET /v2/silo/status`.
- **Search Silo Tools Tab (`#panel_silo`)**: Run **Fetch Research Brief** (`POST /v2/silo/brief`), **Live SERP Snapshot** (`POST /v2/silo/serp`), **Site Audit** (`POST /v2/silo/site-audit`), **GEO 2027 & AI Citations** (`POST /v2/silo/geo2027`), and **Site Content Pack** (`POST /v2/silo/content-pack`), inspect JSON output, and attach briefs directly into the Article Brief form.
- **Search Silo HANDOFF Map Browser (`#handoff_map_panel`)**: Browse ordered silo pages via **Load Handoff Map** (`GET /v2/handoff/map`), load any page verbatim into the Article Brief via **Load into Brief** (`GET /v2/handoff/page`), or export every handoff JSON/map file as `handoff-<domain>.zip` via **Download All (ZIP)** (`#btn_download_handoff_zip`, hitting `GET /v2/handoff/bundle.zip?domain=<own_domain>`).
- **FastAPI Proxy & Model Catalog**: Inspect `stateless_llm_proxy` readiness (`21/21` models) and select models directly.
- **Local Langflow Graphs (`#local_graphs_panel`)**: `GET /v2/local-graphs`, `POST /v2/local-graphs/run-article`, `POST /v2/local-graphs/run-council`.
- **Additional Studio/Server Endpoints**:
  - `GET http://127.0.0.1:8088/health`
  - `POST http://127.0.0.1:8088/v2/site-discovery`
  - `GET http://127.0.0.1:8088/v2/system-readiness`
  - `GET http://127.0.0.1:8088/v2/column-wiring-audit`
  - `GET http://127.0.0.1:8088/v2/published-artifacts` (and `/v2/published-artifacts/file?name=<rel_path>[&download=1]`)
  - `GET http://127.0.0.1:8088/v2/handoff/map?domain=<own_domain>[&priority=high|medium|low]`
  - `GET http://127.0.0.1:8088/v2/handoff/page?domain=<own_domain>&page_id=<page_id>`
  - `GET http://127.0.0.1:8088/v2/handoff/bundle.zip?domain=<own_domain>[&country=<code>]`
  - `GET http://127.0.0.1:8088/v2/local/traces?limit=50` (alias `/v2/local-traces`)

---

## 6. Turnkey CLI: Single Article & CSV/Excel Batch

### Single Article
```powershell
python scripts/local_generate_article.py `
  --keyword "kubernetes finops cost allocation" `
  --location "United States" `
  --site-base-url "https://finops.cloudledger.io" `
  --site-description "CloudLedger is a B2B SaaS FinOps platform for Kubernetes engineering teams." `
  --topics-outcome "Namespace chargeback, spot node autoscaling | Outcome: Book a FinOps audit" `
  --archetype technical_deep_dive `
  --cms-target nextjs `
  --dry-run
```

Supported `--archetype`: `informational_blog`, `landing_page_sales`, `main_service_page`, `technical_deep_dive`.  
Supported `--cms-target`: `wordpress`, `webflow`, `shopify`, `nextjs`, `all`.  
Pass `--no-defer-media` to include Stage `L5` media generation (default is `--defer-media`).

### Multi-Row CSV / Excel Batch
```powershell
python scripts/local_generate_article.py `
  --batch-csv path\to\briefs.csv `
  --output-dir data\local_articles\my_batch `
  --cms-target all `
  --dry-run
```

### Publish-Ready Output Folder (7 Files per Article)
| File | Contents |
|---|---|
| `article.html` | Complete HTML5 SSR page with JSON-LD `@graph` and `<details>` FAQ |
| `article.md` | Long-form Markdown with YAML frontmatter and clickable TOC |
| `seo_head.json` | SEO/GEO metadata + compiled `<head>` tags |
| `schema_graph.json` | Clean JSON-LD `@graph` (retired `FAQPage`/`HowTo` stripped) |
| `deliverable_bundle.json` | Full bundle: media/commerce packs + CMS import payloads |
| `audit_and_score.json` | Deterministic HTML5 SEO audit + Masterpiece 6-dimension score |
| `summary.json` | Compact publish-readiness summary |

Batch runs also export the 63-column (`60` active `L1`–`L7` + `3` summary) `batch_export.csv` and `batch_export.xlsx`.

---

## 7. Local CMS Release Pack Exporter & Draft-Only CMS Pusher

### Release Pack Exporter (`scripts/local_cms_exporter.py`)
Compile any single article folder or multi-article batch directory into a complete 9-file CMS & Site Release Pack (`wordpress_post.json`, `webflow_item.json`, `shopify_article.json`, `nextjs_page.mdx`, `sitemap.xml`, `robots.txt`, `llms.txt`, `interlinking_graph.json`, `release_manifest.json`) with zero auto-publish:

```powershell
python scripts/local_cms_exporter.py `
  --input-dir data\local_articles\kubernetes-finops-cost-allocation-united-states `
  --output-dir data\local_articles\kubernetes-finops-cost-allocation-united-states\release_pack
```

### Draft-Only CMS Pusher (`scripts/local_cms_pusher.py` & `POST /v2/push-cms-draft`)
Push a release-pack payload as a **strictly draft-locked** entry (live auto-publishing is structurally impossible: WordPress `status="draft"`, Webflow `isDraft=True, isArchived=False`, Shopify `published=False`, Next.js `draft: true`). Defaults to `--dry-run` (or `dry_run: true` on `POST /v2/push-cms-draft`), enforces SSRF & redirect protection, and redacts all credentials:

```powershell
# Preview draft payload without network writes (default --dry-run)
python scripts/local_cms_pusher.py --target wordpress_rest_v2 --input data\local_articles\my_slug\release_pack\wordpress_post.json --dry-run

# Push draft to WordPress / Webflow / Shopify using .env.local credentials
python scripts/local_cms_pusher.py --target wordpress_rest_v2 --input data\local_articles\my_slug\release_pack\wordpress_post.json --push-draft

# Export Next.js MDX draft locally
python scripts/local_cms_pusher.py --target nextjs_app_router --input data\local_articles\my_slug\release_pack\nextjs_page.mdx --nextjs-dir data\local_state\cms_exports --push-draft
```

---

## 8. Smoke Demo & 4-Archetype Quality Benchmark

```powershell
# Two-subject showcase smoke demo
python scripts/local_smoke_demo.py --output-dir data\local_articles\smoke_demo

# 4-archetype / 4-domain local quality benchmark
python scripts/local_quality_benchmark.py --dry-run --output-dir data\local_articles\quality_benchmark
```

---

## 9. Local Langflow v2 Graph Executors (Article & 5-Model Council)

Execute both exported Langflow v2 DAG JSONs directly on your PC without deploying Langflow (with optional `--llm-model`, `--research-brief-path`, and `--research-brief-sha256` pass-through):

```powershell
# 1. 6-node Article Masterpiece Graph (offline dry-run or against local server)
python scripts/run_local_langflow_article_graph.py --dry-run --output-dir data\local_articles\langflow_article
python scripts/run_local_langflow_article_graph.py --runner-url http://127.0.0.1:8088 --llm-model auto --output-dir data\local_articles\langflow_article

# 2. 10/12-node 5-Model Self-Improvement Council Graph
python scripts/run_local_council_graph.py --field-id L2-101 --dry-run --output-dir data\local_articles\langflow_council

# 3. Combined 1-command smoke runner for BOTH local graphs
python scripts/run_local_all_graphs_smoke.py --output-dir data\local_articles\graphs_smoke
```

---

## 10. Full Verification Commands

```powershell
# Targeted local PC suites (from waterfall-content-os/waterfall-content-os)
python -m unittest discover -s tests -p "test_local_*.py" -v

# Individual Hydrogen stack verification suites
python -m unittest tests/test_local_env_template_and_docs.py -v
python -m unittest tests/test_masterpiece_scorer_defer_media.py -v
python -m unittest tests/test_full_seo_local_stack_launcher.py -v
python -m unittest tests/test_local_search_silo_bridge.py -v
python -m unittest tests/test_local_studio_ui.py -v
python -m unittest tests/test_local_cms_pusher.py -v
python -m unittest tests/test_langflow_article_masterpiece_flow.py -v
python -m unittest tests/test_local_e2e_integration.py -v

# Full Waterfall regression suite
python -m pytest tests -q

# Unified 3-app zero-GCP operator checks & modes (from outer repo root D:\GitHub\Websites\seo)
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Doctor -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Check -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bridge -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Serve
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Status -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode TestFast -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode TestFull -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode SiteAudit -HtmlFile article.html -Url https://example.com/ -OutputDir .local_runtime/audit -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode ArticleGate -Article article.md -MinScore 70 -OutputJson .local_runtime/gate.json -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Interview -SiteUrl https://example.com -Keyword "enterprise seo audit" -LocalFiles site_drop/ -AnswersFile answers.json -ExportEvidence .local_runtime/evidence.json -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Pipeline -Keyword "enterprise seo audit" -SiteUrl https://example.com -EvidenceFile .local_runtime/evidence.json -OutputDir .local_runtime/pipeline_run -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Pipeline -HandoffFile <path> -OutputDir .local_runtime/pipeline_handoff -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Pipeline -HandoffZip <PATH.zip> [-HandoffPageId <SLUG>] -OutputDir .local_runtime/pipeline_handoff -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bundle -OutputDir .local_runtime/handoff -IncludeDoctor -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bundle -VerifyBundle .local_runtime/handoff -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Handoff -Project <project> [-PageId <id>] [-Priority high|medium|low] [-DryRun|-Go]

# Cross-platform Python operator CLIs (from outer repo root D:\GitHub\Websites\seo)
python scripts/local_doctor.py --json
python scripts/run_local_stack.py --check --json
python scripts/run_local_stack.py --bridge-check --json
python scripts/local_bridge_e2e.py --json
python scripts/local_site_audit_cli.py --html-file article.html --url https://example.com/ --output-dir .local_runtime/audit --json
python scripts/local_article_gate_cli.py --article article.md --min-score 70 --output-json .local_runtime/gate.json --json
python scripts/local_evidence_interview_cli.py --site-url https://example.com --keyword "enterprise seo audit" --local-files site_drop/ --answers-file answers.json --verify-extracted --export-evidence .local_runtime/evidence.json --json
python scripts/local_run_offline_pipeline.py --keyword "enterprise seo audit" --url https://example.com --evidence-file .local_runtime/evidence.json --output-dir .local_runtime/pipeline_run --json
python scripts/local_run_offline_pipeline.py --handoff-file <path> --output-dir .local_runtime/pipeline_handoff --json
python scripts/local_run_offline_pipeline.py --handoff-zip <PATH.zip> [--handoff-page-id <SLUG>] --output-dir .local_runtime/pipeline_handoff --json
python scripts/local_export_bundle.py --output-dir .local_runtime/handoff --include-doctor --json
python scripts/search_silo_pages.py run <project> [--page <id>] [--priority high|medium|low] [--dry-run | --go]
python scripts/search_silo_pages.py export-zip <project> --out <PATH.zip> [--priority high|medium|low]
```

`-Mode Handoff` delegates to `waterfall-content-os/waterfall-content-os/scripts/search_silo_pages.py` (`scripts/search_silo_pages.py` inside Waterfall), supporting `-Project <project>`, optional `-PageId <id>`, `-Priority high|medium|low`, `-Bucket`, `-StateFile`, `-OutputDir`, and `-DryRun` (default) or `-Go`. For read-only GCS ZIP export from the outer repo root, run `python waterfall-content-os/waterfall-content-os/scripts/search_silo_pages.py export-zip <project> --out <PATH.zip>`.

---

## 11. Per-Website AI Evidence Interview -> `L4-904` Publishable Article Workflow

Eliminate `L4-904 = INSUFFICIENT_EVIDENCE` and `L6-501 <= 69.9` blocks without auto-publishing:

1. **Ingest Site & Generate Tailored Questions**: Use **Ingest Site & Generate Tailored Questions** (`POST /v2/evidence/ingest`) in `/v2/studio` (or `local_evidence_interview_cli.py` from the outer `D:\GitHub\Websites\seo` workspace root). When a site blocks crawlers with HTTP 403, drop local HTML/Markdown/TXT exports via the Studio Local Paths box (`--local-files` in CLI).
2. **Verify Claims & Persist to Site Evidence Vault**: Submit Q&A answers and verified extracted claims (**Compile & Save to Site Evidence Vault** via `POST /v2/evidence/interview/submit`, or `--answers-file --verify-extracted --export-evidence` in CLI). The deterministic `l4_904_evidence_gate.py` checks `>= 3` verified items across diverse categories and emits `L4-904 = PASS`, `L6-501 >= 80`, and `L6-502 = READY_FOR_HUMAN_REVIEW` (never `PUBLISHED`).
3. **Run Offline Pipeline or Studio Generation**: Enable `#use_vault_evidence_toggle` in `/v2/studio` (or run `local_run_offline_pipeline.py --evidence-file ...` from `D:\GitHub\Websites\seo`) so real cited proof points render in `L4-904` (`article.md` & `article.html`) and package cleanly into a SHA-256 verified handoff bundle.
