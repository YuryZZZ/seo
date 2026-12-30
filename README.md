# SEO/GEO Framework

A comprehensive Python-based framework for Search Engine Optimization (SEO) and Generative Engine Optimization (GEO).

## Overview

This framework automates complex SEO tasks, provides robust auditing capabilities, handles keyword tracking and analytics, and includes a full suite of AI-assisted content generation tools. It features 10 specialized agent roles that work together to create highly optimized content.

## Features

- **Technical SEO Auditing**: Crawls sites to detect broken links, missing meta tags, and alt attributes.
- **Content Generation**: Leverages multi-provider LLMs (OpenAI, Anthropic, Gemini, DeepSeek) for writing optimized content.
- **Local SEO & Internationalization**: Generates multi-location schema and manages hreflang tagging.
- **Analytics & Reporting**: Integrates with Google Search Console for keyword tracking and anomaly detection.
- **Automated Deployments**: Easily deployable to Google App Engine or Cloud Run natively.
- **CLI Interface**: Perform audits and generate sitemaps straight from your terminal.

## Requirements

- Python 3.12+
- Dependencies in `requirements.txt`
- API Keys for your preferred LLM providers (e.g., `OPENAI_API_KEY`, `GEMINI_API_KEY`)
- Service account key for Google Cloud integrations

## Installation

```bash
git clone https://github.com/YuryZZZ/seo.git
cd seo
pip install -r requirements.txt
```

## Zero-GCP Local PC Operator Runbook

All three local services — **Root SEO/GEO API** (`127.0.0.1:8080`), **Search Silo Studio & API** (`127.0.0.1:8081`), and **Waterfall Content OS v2 Runner** (`127.0.0.1:8082`) — run completely offline on a local PC using isolated SQLite / `.local_runtime/` storage with **zero GCP, zero external network, and zero paid API calls**. The local launchers automatically strip cloud/paid environment variables.

### Windows PowerShell Unified Launcher (`scripts/Start-LocalSEOStack.ps1`)

| Mode | Command | What it does |
|---|---|---|
| `Doctor` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Doctor -Json` | Runs `scripts/local_doctor.py` workstation diagnostics (Python, packages, loopback ports, SQLite temp round-trip, `pytest.ini`, entrypoints, env hygiene). |
| `Check` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Check -Json` | Runs `scripts/run_local_stack.py --check --json` in-process verification across all 3 apps, including Waterfall `POST /v2/site-discovery` and `GET /v2/local-graphs`. |
| `Bridge` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bridge -Json` | Runs `scripts/run_local_stack.py --check --bridge-check --json` (equivalent to `-Mode Check -BridgeCheck -Json`), exercising the 3-app local E2E bridge. |
| `Serve` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Serve` | Launches all 3 services locally on `127.0.0.1:8080`, `:8081`, and `:8082` under `.local_runtime/`. |
| `Status` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Status -Json` | Probes `/health` on each configured local port and reports `UP`/`DOWN`. |
| `TestFast` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode TestFast -Json` | Runs `scripts/run_local_test_suite.py --profile fast --json` across Doctor, all-3-UIs zero-`innerHTML` gate, Waterfall Contracts, and Waterfall Studio loopback E2E (supports `-DryRun`). |
| `TestFull` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode TestFull -Json` | Runs `scripts/run_local_test_suite.py --profile full --json` across all 4 apps including 3-app bridge E2E, stack launcher, full Search Silo bare-pytest suite, and root core/security suites (supports `-DryRun`). |
| `Bundle` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bundle -OutputDir .local_runtime/handoff -IncludeDoctor -Json` | Delegates to `scripts/local_export_bundle.py` to package local brief/article/audit/doctor artifacts into a SHA-256 verified offline handoff bundle (supports `-Brief`, `-Article`, `-Audit`, `-IncludeDoctor`, and `-VerifyBundle`). |
| `SiteAudit` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode SiteAudit -HtmlFile page.html -Url https://example.com/ -OutputDir .local_runtime/audit -Json` | Delegates to `scripts/local_site_audit_cli.py` for offline HTML/URL SEO auditing, writing `site_audit.json` + `SITE_AUDIT_REPORT.md` (supports `-HtmlFile`, `-Url`, `-OutputDir`, `-MinScore`). |
| `ArticleGate` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode ArticleGate -Article article.md -MinScore 70 -OutputJson .local_runtime/gate.json -Json` | Delegates to `scripts/local_article_gate_cli.py` for deterministic 7-gate offline Waterfall article quality scoring (supports `-Article`, `-MinScore`, `-OutputJson`). |
| `Interview` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Interview -SiteUrl https://example.com -Keyword "enterprise seo audit" -LocalFiles site_drop/ -AnswersFile answers.json -ExportEvidence .local_runtime/evidence.json -Json` | Delegates to `scripts/local_evidence_interview_cli.py` to ingest local site drops (or 403-resilient crawl), generate tailored per-website Q&A, persist verified proof points into the SQLite Site Evidence Vault, evaluate `L4-904` / `L6-501` / `L6-502`, and export `first_party_evidence.json` (supports `-SiteUrl`, `-Keyword`, `-LocalFiles`, `-AnswersFile`, `-ExportEvidence`, `-VaultDir`, `-VerifyExtracted`, `-Crawl`). |
| `Pipeline` | `pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Pipeline -Keyword "enterprise seo audit" -SiteUrl https://example.com -EvidenceFile .local_runtime/evidence.json -OutputDir .local_runtime/pipeline_run -Json` | Delegates to `scripts/local_run_offline_pipeline.py` to run the full 4-stage offline pipeline (Search Silo brief → Waterfall article with `L4-904` evidence injection → quality/evidence/site audit gates → SHA-256 verified handoff bundle). |

### Cross-Platform Python Operator CLIs

```bash
# 1. Local PC workstation diagnostics (zero GCP / zero network)
python scripts/local_doctor.py --json

# 2. In-process 3-app readiness check (Root API + Search Silo + Waterfall /v2/site-discovery & /v2/local-graphs)
python scripts/run_local_stack.py --check --json

# 3. Full 3-app check + cross-app E2E bridge verification
python scripts/run_local_stack.py --bridge-check --json

# 4. Standalone deterministic 3-app E2E bridge runner (Search Silo -> Waterfall -> Root SEO/GEO validation)
python scripts/local_bridge_e2e.py --json

# 5. One-command zero-GCP local test suite runner across all 4 apps (fast or full profile)
python scripts/run_local_test_suite.py --profile fast --json
python scripts/run_local_test_suite.py --profile full --json

# 6. Offline local HTML site audit & Waterfall article quality gate CLIs
python scripts/local_site_audit_cli.py --html-file page.html --url https://example.com/ --output-dir .local_runtime/audit --json
python scripts/local_article_gate_cli.py --article article.md --min-score 70 --output-json .local_runtime/gate.json --json

# 7. Per-Website AI Evidence Interview -> L4-904 Publishable Article Pipeline (offline, zero auto-publish)
python scripts/local_evidence_interview_cli.py --site-url https://example.com --keyword "enterprise seo audit" --local-files site_drop/ --answers-file answers.json --verify-extracted --export-evidence .local_runtime/evidence.json --json
python scripts/local_run_offline_pipeline.py --keyword "enterprise seo audit" --url https://example.com --evidence-file .local_runtime/evidence.json --output-dir .local_runtime/pipeline_run --json

# 8. Package and SHA-256 verify a portable offline handoff bundle
python scripts/local_export_bundle.py --output-dir .local_runtime/handoff --include-doctor --json
python scripts/local_export_bundle.py --verify .local_runtime/handoff --json

# 9. Start all 3 local services together
python scripts/run_local_stack.py --serve
```

### Per-Website AI Evidence Interview → `L4-904` Publishable Article Workflow

1. **Discover & Extract (`-Mode Interview` or Studio `POST /v2/evidence/ingest`)**: Drop local HTML/Markdown/TXT site exports (`-LocalFiles`) or run a 403-resilient crawl to extract candidate claims and generate website-specific, keyword-specific Q&A questions.
2. **Verify & Persist to Site Evidence Vault (`-AnswersFile` / `POST /v2/evidence/interview/submit`)**: Answer tailored questions and approve verified claims. Claims are normalized into canonical `first_party_evidence.json`, saved in the per-domain SQLite Evidence Vault, and evaluated by `l4_904_evidence_gate.py` (`L4-904 = PASS`, `L6-501 >= 80`, `L6-502 = READY_FOR_HUMAN_REVIEW` — never auto-published).
3. **Generate & Package (`-Mode Pipeline` or Studio `use_vault_evidence: true`)**: Pass `-EvidenceFile .local_runtime/evidence.json` into `scripts/local_run_offline_pipeline.py` (or toggle `#use_vault_evidence_toggle` in Waterfall Studio `/v2/studio`) so real cited proof points are injected into `L1-000` / `L4-904` (`article.md` & `article.html`) and sealed into a SHA-256 verified handoff bundle.

### Key Local Service URLs & Endpoints

- **Root SEO/GEO API (`http://127.0.0.1:8080`)**: `/dashboard`, `/docs`, `/health`, `/api/v1/profile`, `/api/v1/local/preload/costs-contracts`, `POST /api/v1/local/preload/costs-contracts/blueprint`
- **Search Silo Studio (`http://127.0.0.1:8081`)**: `/` (Studio UI), `/health`, `/ui/config`, `/silo/costs-contracts/developments` (see [search-silo/README.md](search-silo/README.md))
- **Waterfall Content OS v2 (`http://127.0.0.1:8082`)**: `/v2/studio` (Local Studio UI), `/health`, `/v2/system-readiness`, `POST /v2/site-discovery` (deterministic `site_discovery_v1` plan), `GET /v2/local-graphs` (`POST /v2/local-graphs/run-article`, `POST /v2/local-graphs/run-council`), `/v2/published-artifacts` (see [LOCAL_PC_QUICKSTART.md](waterfall-content-os/waterfall-content-os/docs/LOCAL_PC_QUICKSTART.md))

## Usage

You can use the CLI or run the built-in API server.

### Command Line Interface

Run a technical SEO audit on a website:
```bash
python seo_cli.py audit https://example.com --max-pages 50
```

Generate a sitemap for a list of URLs:
```bash
python seo_cli.py sitemap https://example.com
```

### API Server

Start the FastAPI server locally:
```bash
python seo_cli.py serve --port 8080
# or via Makefile
make serve
```

Access the API documentation at `http://localhost:8080/docs`

## Examples

See the `examples/` directory for standalone scripts demonstrating how to interact with the library programmatically.

- `examples/generate_sitemap.py`
- `examples/audit_site.py`

## Architecture

The project is structured into modular components:
- `src/api/`: FastAPI routes and endpoints
- `src/auditor.py`: Web crawler and HTML analysis
- `src/seo_analytics.py`: Google Search Console integrations and metrics
- `src/content_generator.py`: LLM integrations and content scaffolding
- `src/local_intl.py`: Multi-region schemas and hreflang builders
- `tests/`: Extensive Pytest suite for all modules

## Deployment

### Google App Engine
A deploy script is provided to deploy seamlessly to Google App Engine standard environment.

```powershell
./deploy.ps1
```
*(Requires `gcloud` CLI installed and authenticated)*

### Cloud Run
You can also deploy it to Cloud Run natively using `app.yaml` equivalent configurations or source-based deployment.

## Contributing

Please see `CONTRIBUTING.md` for details on our code of conduct, and the process for submitting pull requests.

## License

MIT License
