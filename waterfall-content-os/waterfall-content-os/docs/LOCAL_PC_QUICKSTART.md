# Waterfall Content OS — Local PC Quickstart (Zero GCP Spend)

Run the full 60-column `L1`–`L7` Enterprise Waterfall pipeline, Local Studio UI (`v2.4.0`), single/batch CLI generator, draft-safe CMS & Site Release Pack exporter, 4-archetype quality benchmark, and both local Langflow v2 graph executors **100% locally on your Windows PC** with Python 3 standard library only and **zero GCP / Cloud Run / GCS spend**.

---

## 1. Prerequisites

- **Python 3.10+** on `PATH` (`python --version`)
- **Zero pip installs required** for the local server, CLI, batch runner, CMS exporter, benchmark, and Langflow local graph executors
- Repo directory:
  ```powershell
  cd D:\GitHub\Websites\seo\waterfall-content-os\waterfall-content-os
  ```

---

## 2. One-Command Local Studio Launch (Windows)

Launch `scripts/run_local_waterfall_server.py` on `127.0.0.1:8088`, wait for `/health`, optionally run the 2-article smoke demo or 4-archetype quality benchmark, and open the Local Studio UI in your browser:

```powershell
# Start Local Studio and open browser
.\Start-WaterfallLocalStudio.ps1 -OpenBrowser

# Custom port + showcase smoke demo + 4-archetype quality benchmark + browser
.\Start-WaterfallLocalStudio.ps1 -Port 8088 -OpenBrowser -GenerateDemo -RunBenchmark
```

Or start the Python server directly:

```powershell
python scripts/run_local_waterfall_server.py --host 127.0.0.1 --port 8088
```

Key local endpoints:
- **Studio UI (`v2.4.0`):** `http://127.0.0.1:8088/v2/studio` (press `Ctrl+Enter` in the brief form to run generation; includes Site Discovery & Local Graphs status panels)
- **Health:** `http://127.0.0.1:8088/health`
- **Redacted Local Config:** `http://127.0.0.1:8088/v2/local-config`
- **Configured Local LLM Providers:** `http://127.0.0.1:8088/v2/local-providers`
- **Deterministic Site Discovery:** `POST http://127.0.0.1:8088/v2/site-discovery` (deterministic `site_discovery_v1` plan + normalized evidence summary; zero GCP / zero network)
- **Local Langflow Graphs API:** `GET http://127.0.0.1:8088/v2/local-graphs` (`POST /v2/local-graphs/run-article`, `POST /v2/local-graphs/run-council`; rendered live in Studio UI `#local_graphs_panel`)
- **System Readiness:** `http://127.0.0.1:8088/v2/system-readiness`
- **60-Column Wiring Audit:** `http://127.0.0.1:8088/v2/column-wiring-audit`
- **Local Saved Artifacts:** `http://127.0.0.1:8088/v2/published-artifacts` (and `GET /v2/published-artifacts/file?name=<rel_path>[&download=1]` for preview/download)
- **Offline Langfuse JSONL Traces:** `http://127.0.0.1:8088/v2/local/traces?limit=50` (alias `/v2/local-traces`)

> **Unified 3-App Stack Note:** Standalone `Start-WaterfallLocalStudio.ps1` defaults to port `8088`. From the repository root (`D:\GitHub\Websites\seo`), use `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1` (`-Mode Doctor`, `Check`, `Bridge`, `Serve`, `Status`) or `python scripts/run_local_stack.py` to run diagnostics, in-process checks (including `/v2/site-discovery` and `/v2/local-graphs`), the 3-app bridge (`scripts/local_bridge_e2e.py`), or all 3 servers together (`:8080` Root SEO/GEO, `:8081` Search Silo, `:8082` Waterfall).

All checkpoints, human-review approval ledgers, and published deliverables are stored locally under `data/local_state/` (configurable via `--state-dir` or `WATERFALL_LOCAL_STATE_DIR`).

---

## 3. `.env.local` & Optional Live LLM Providers

Without any API key, use `--dry-run` (CLI/graphs) or `dry_run: true` (Studio) for instant deterministic offline synthesis and full 60-column validation.

For live prose generation on your PC, create a `.env.local` (or `.env`) file in the repo root (loaded automatically on startup by `scripts/local_env_loader.py` without overwriting shell env vars and with strict secret redaction) and set **any one** of:

```dotenv
# Optional proxy or direct provider keys (never printed or exposed via API)
STATELESS_LLM_PROXY_URL=
OPENROUTER_API_KEY=
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
DEEPSEEK_API_KEY=
GEMINI_API_KEY=
ZAI_API_KEY=
QWEN_API_KEY=
# Or local Ollama:
OLLAMA_BASE_URL=http://127.0.0.1:11434/v1
```

Verify redacted runtime status & detected providers (raw keys are never returned):
- `GET http://127.0.0.1:8088/v2/local-config`
- `GET http://127.0.0.1:8088/v2/local-providers`

---

## 4. Turnkey CLI: Single Article & CSV/Excel Batch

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

## 5. Local CMS & Site Release Pack Exporter (Draft-Safe, Fail-Closed)

Compile any single article folder or multi-article batch directory into a complete 9-file CMS & Site Release Pack (`wordpress_post.json`, `webflow_item.json`, `shopify_article.json`, `nextjs_page.mdx`, `sitemap.xml`, `robots.txt`, `llms.txt`, `interlinking_graph.json`, `release_manifest.json`) with zero auto-publish:

```powershell
python scripts/local_cms_exporter.py `
  --input-dir data\local_articles\kubernetes-finops-cost-allocation-united-states `
  --output-dir data\local_articles\kubernetes-finops-cost-allocation-united-states\release_pack
```

---

## 6. Smoke Demo & 4-Archetype Quality Benchmark

### Two-Subject Showcase Smoke Demo
```powershell
python scripts/local_smoke_demo.py --output-dir data\local_articles\smoke_demo
```

### 4-Archetype / 4-Domain Local Quality Benchmark
Runs all 4 archetypes across 4 unrelated domains (FinOps, Healthcare Diagnostics, Renewable Energy Storage, Industrial Robotics) through `local_generate_article.py` + `local_cms_exporter.py`, verifies zero industry cross-contamination, and writes `benchmark_scorecard.json` + `benchmark_scorecard.md`:

```powershell
python scripts/local_quality_benchmark.py --dry-run --output-dir data\local_articles\quality_benchmark
```

---

## 7. Local Langflow v2 Graph Executors (Article & 5-Model Council)

Execute both exported Langflow v2 DAG JSONs directly on your PC without deploying Langflow:

```powershell
# 1. 6-node Article Masterpiece Graph (offline dry-run or against local server)
python scripts/run_local_langflow_article_graph.py --dry-run --output-dir data\local_articles\langflow_article
python scripts/run_local_langflow_article_graph.py --runner-url http://127.0.0.1:8088 --output-dir data\local_articles\langflow_article

# 2. 10/12-node 5-Model Self-Improvement Council Graph
python scripts/run_local_council_graph.py --field-id L2-101 --dry-run --output-dir data\local_articles\langflow_council

# 3. Combined 1-command smoke runner for BOTH local graphs
python scripts/run_local_all_graphs_smoke.py --output-dir data\local_articles\graphs_smoke
```

---

## 8. Run Local Verification & Full Regression Suite

```powershell
# Targeted local PC suites (from waterfall-content-os/waterfall-content-os)
python -m unittest discover -s tests -p "test_local_*.py" -v

# Full Waterfall regression suite
python -m pytest tests -q

# Unified 3-app zero-GCP operator checks (from repo root)
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Doctor -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode TestFast -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode SiteAudit -HtmlFile article.html -Url https://example.com/ -OutputDir .local_runtime/audit -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode ArticleGate -Article article.md -MinScore 70 -OutputJson .local_runtime/gate.json -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Interview -SiteUrl https://example.com -Keyword "enterprise seo audit" -LocalFiles site_drop/ -AnswersFile answers.json -ExportEvidence .local_runtime/evidence.json -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Pipeline -Keyword "enterprise seo audit" -SiteUrl https://example.com -EvidenceFile .local_runtime/evidence.json -OutputDir .local_runtime/pipeline_run -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bundle -OutputDir .local_runtime/handoff -IncludeDoctor -Json
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bundle -VerifyBundle .local_runtime/handoff -Json
python scripts/local_doctor.py --json
python scripts/run_local_stack.py --check --json
python scripts/run_local_stack.py --bridge-check --json
python scripts/local_bridge_e2e.py --json
python scripts/local_site_audit_cli.py --html-file article.html --url https://example.com/ --output-dir .local_runtime/audit --json
python scripts/local_article_gate_cli.py --article article.md --min-score 70 --output-json .local_runtime/gate.json --json
python scripts/local_evidence_interview_cli.py --site-url https://example.com --keyword "enterprise seo audit" --local-files site_drop/ --answers-file answers.json --verify-extracted --export-evidence .local_runtime/evidence.json --json
python scripts/local_run_offline_pipeline.py --keyword "enterprise seo audit" --url https://example.com --evidence-file .local_runtime/evidence.json --output-dir .local_runtime/pipeline_run --json
python scripts/local_export_bundle.py --output-dir .local_runtime/handoff --include-doctor --json
```

---

## 9. Per-Website AI Evidence Interview → `L4-904` Publishable Article Workflow

Eliminate `L4-904 = INSUFFICIENT_EVIDENCE` and `L6-501 <= 69.9` blocks without auto-publishing:

1. **Ingest Site & Generate Tailored Questions**: Run `-Mode Interview` (`scripts/local_evidence_interview_cli.py`) or use **Ingest Site & Generate Tailored Questions** (`POST /v2/evidence/ingest`) in `/v2/studio`. When a site blocks crawlers with HTTP 403, drop local HTML/Markdown/TXT exports via `-LocalFiles` or the Studio Local Paths box.
2. **Verify Claims & Persist to Site Evidence Vault**: Submit Q&A answers and verified extracted claims (`-AnswersFile -VerifyExtracted -ExportEvidence` or **Compile & Save to Site Evidence Vault** via `POST /v2/evidence/interview/submit`). The deterministic `l4_904_evidence_gate.py` checks `>= 3` verified items across diverse categories and emits `L4-904 = PASS`, `L6-501 >= 80`, and `L6-502 = READY_FOR_HUMAN_REVIEW` (never `PUBLISHED`).
3. **Run 4-Stage Offline Pipeline or Studio Generation**: Run `-Mode Pipeline` (`scripts/local_run_offline_pipeline.py --evidence-file ...`) or enable `#use_vault_evidence_toggle` in `/v2/studio` so real cited proof points render in `L4-904` (`article.md` & `article.html`) and package cleanly into a SHA-256 verified handoff bundle.
