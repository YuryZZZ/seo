# search-silo

## Desktop app

Double-click `Open Search Silo.cmd` (needs Python 3.10+; no packages to install). The app opens at
`http://127.0.0.1:8765` and has four parts: Connections, Sites, Runs and Report.

- **Google Search Console, Google Ads, Bing**: browser sign-in. Google and Bing each need a one-time client; the app shows the steps.
- **Keys already in Google Secret Manager**: one Google Cloud sign-in (`gcloud auth login`), then choose which to use. Read-only.
- **Other services** issue keys only: Add key opens their page and a native window that hides the key.
- Sign-ins are saved in `%LOCALAPPDATA%\\SearchSilo`, encrypted for your Windows account. Nothing is written to this folder.
- `Run Search Silo now.cmd` runs every site without a window; the app's daily schedule uses it.


search-silo collects search data for any website: its own Search Console and Bing data, the results
for each keyword across several search engines, the pages that rank, and how AI answer engines
cite the site. It stores the results in SQLite (default) or Cloud SQL PostgreSQL (`SEARCH_SILO_DB`
or `DATABASE_URL`) with `site_domain` multi-tenant isolation, builds reusable 2027 SEO/GEO Silo
Maps (`silo_mapper`), and reports where a site stands against the pages that rank.

It is project-independent. Every command takes the site as a parameter, and it imports nothing from
the rest of the repository.

**House rule:** a provider returns real data or a status (`not_configured`, `not_supported`, `error`).
It never returns invented keywords, volumes, rankings or metrics.

## What it connects

| Source | What it gives | Auth | State |
|---|---|---|---|
| Google Search Console | Queries, pages, clicks, position for your own site; AI Overview and AI Mode slice; sitemaps | Service account (keyless ADC) or OAuth popup | Built |
| Bing Webmaster Tools | Queries and pages for your own site | `BING_WEBMASTER_API_KEY` or OAuth popup | Built |
| Serper | Google organic results, People Also Ask, related searches | API key | Built but never called live |
| SerpApi | Google, Bing, DuckDuckGo, Yahoo, Yandex, Baidu, Naver results; Google result-page features | API key | Built but never called live |
| Brave Search API | Brave's own index | API key | Built but never called live |
| DuckDuckGo Instant Answer | Abstracts and related topics (not ranked results) | None | Built |
| PageSpeed Insights | Lab score and field Core Web Vitals for a URL | API key | Built but never called live |
| Chrome UX Report | Real-user Core Web Vitals p75 for a URL or origin | API key | Built but never called live |
| Knowledge Graph Search | Entity lookup | API key | Built but never called live |
| Open PageRank | Rough domain authority score | API key | Built but never called live |
| IndexNow | Submit new URLs to Bing, Yandex, Naver, Seznam, Yep | Own key | Built but never called live |
| Perplexity Sonar | AI answers with the URLs they cite | API key | Built but never called live |
| OpenAI web search | ChatGPT-style answers with the URLs they cite | API key | Built but never called live |
| Gemini with Search grounding | Gemini answers with the sources it cites | Vertex AI IAM (`VERTEX_PROJECT=legalai-480809-eb863`, `GEMINI_SEARCH_MODEL=gemini-4-carbon`) or `GEMINI_API_KEY` | Vertex AI wired in Studio (`studio.html`); `GEMINI_API_KEY` test-verified only |
| FastAPI Frontier LLM Fleet (`fastapi_llm`) | 21 curated Top & Flash models (Claude 5.5, GPT-6.2, Gemini 4, DeepSeek V4, Kimi K3.1, GLM 5.4/5.3, Qwen, Seed 2.0) | `STATELESS_LLM_PROXY_API_KEY` | Wired in Studio & `/silo/*` |
| Langflow 1.14.1 (`silo_mapper`) | 2027 Silo Map & content generation (`e79c95f7-5dba-4b08-b9c6-514447949982`) with direct fallback | `LANGFLOW_URL`, `DEFAULT_LANGFLOW_FLOW_ID` | Wired in Studio with direct model fallback |
| Google Ads Keyword Planner | Monthly search volume per keyword | Developer token and Google account (ADC or popup OAuth) | Built but never called live |
| DataForSEO Keywords | Monthly search volume per keyword (paid per request) | Login and password | Built but never called live |
| DataForSEO Backlinks | Backlink and referring-domain totals (paid per request) | Login and password | Built but never called live |
| Page audit | Words, headings, schema types, links, images, author, dates for any public page | None | Built |
| AI crawler access | Which AI search, user and training crawlers `robots.txt` allows | None | Built |
| AI readiness | Server-HTML content, snippets, entity markup, author, dates, canonical, headings | None | Built |

"Built" means run against live services. "Built but never called live" means the code has tests
against fake responses only. See **Limits**. Each provider's endpoint and verification notes are in
`docs/PROVIDERS.md`.

## Quick start

The Docker image uses Python 3.12.

```bash
pip install -r requirements.txt
python -m search_silo status                          # which providers are configured
python -m search_silo audit https://example.com/
python -m search_silo ai-access example.com           # these three need no keys
python -m search_silo ai-ready https://example.com/
```

Then add keys (see `docs/SETUP.md`) and run the research:

```bash
python -m search_silo import-gsc --site sc-domain:example.com --days 90
python -m search_silo research --own-domain example.com --keyword "example keyword" --engines google,bing
python -m search_silo report --own-domain example.com
```

The database defaults to `search_silo.db` (SQLite) in the working directory, or a PostgreSQL /
Cloud SQL DSN (`postgresql://...` / `postgres://...`). Set it with `--db` (placed before the
command) or with the `SEARCH_SILO_DB` (or `DATABASE_URL`) variable:

```bash
python -m search_silo --db data/silo.db report --own-domain example.com
```

## Commands

Run `python -m search_silo <command> --help` for every flag.

**Setup**
- `status`: which providers are configured, what each one is missing, and which engines have a route.

**Own-site data**
- `import-gsc --site SITE [--own-domain D] [--days N] [--no-ai] [--country gb]`: Search Console queries and pages, plus the AI slice unless `--no-ai`.
- `import-bing --site SITE [--own-domain D]`: Bing Webmaster queries and pages.

**Competitor research**
- `research --own-domain D (--keyword K | --keywords-file F) [--engines ...] [--country gb] [--top N] [--no-audit] [--page-speed]`: SERPs for each keyword, then a page audit of every ranking URL. All of it is saved.
- `serp QUERY [--engines ...] [--country gb] [--save --own-domain D]`: one query across engines. Nothing is saved unless `--save` (which requires `--own-domain`).
- `volumes --own-domain D [--keyword K | --keywords-file F] [--country gb] [--language en]`: monthly search volume for the given keywords, or for every keyword in the database.
- `serp-features --own-domain D [--keyword K | --keywords-file F] [--country gb]`: AI Overview, featured snippet, People Also Ask and local pack per keyword.
- `backlinks --own-domain D [--top N]`: backlink totals for your site and the top competing domains.

**AI search**
- `ai-access SITE`: which AI crawlers `robots.txt` lets in, grouped as search, user and training.
- `ai-ready URL`: readiness checks for one page, each with its evidence.
- `ai-citations --own-domain D (--keyword K | --keywords-file F)`: ask the configured answer engines and record who they cite.
- `ai-report --own-domain D`: citation share per engine, the queries without your citation, and the most-cited domains.

**Site health**
- `audit URL`: measure one page. Nothing is saved.
- `site-audit SITE [--limit N] [--save] [--own-domain D]`: audit every page in the site's sitemaps and summarise the issues. `--save` stores each page.
- `logs PATH`: which search and AI crawlers visit, read from a server access log (plain text or `.gz`).

**Exports and reports**
- `report --own-domain D [--country C] [--top N]`: leaderboard of domains, and per keyword your position against the median of the ranking pages.
- `export-briefs --own-domain D [--country C] [--out DIR] [--top N]`: one JSON brief per keyword, plus `index.json`.
- `export-handoff --own-domain D (--out DIR | --zip PATH.zip) [--country C]`: exports HANDOFF.md-compliant `content_map.json` and per-page `page-<page_id>.json` files either to a directory (`--out DIR`) or a single deterministic ZIP archive (`python -m search_silo export-handoff --own-domain <DOMAIN> --zip <PATH.zip>`); `first_party_evidence` is always `[]`, never invented; exits `0` when `handoff_problems_count == 0` and `1` otherwise.
- `html-report --own-domain D [--country C] [--out FILE] [--top N]`: one self-contained HTML dashboard (inline CSS, no scripts, no external requests). Default file is `report.html`.
- `trends --own-domain D [--top N]`: what changed between stored snapshots: rank moves, competitors entering or leaving the top N, AI citation share by day, AI Overview share by day. A change needs an earlier snapshot to compare with.

**Scheduled runs**
- `python -m search_silo.jobs --config sites.json [--only-domain example.com] [--steps a,b]`: runs the listed steps for every site in the config (per-site SQLite files or shared Cloud SQL PostgreSQL partitioned by `site_domain`; scheduled daily at `0 6 * * *` UTC by `search-silo-schedule`).
- `python -m search_silo.jobs --config sites.json --poll-queue`: checks `job_runs` for queued jobs with zero external API calls when idle (scheduled every 15 minutes `*/15 * * * *` by `search-silo-queue-poll`).

## HTTP API & Search Silo Studio

Run locally with `uvicorn search_silo.api:app --port 8090`, or deploy to Cloud Run in **`redbuilt-websites`** via `deploy-redbuilt-websites.ps1`:

- **Live Production URL (`redbuilt-websites`, `europe-west2`, rev `search-silo-api-00010-dwf`):** `https://search-silo-api-236059093063.europe-west2.run.app` (wired to Cloud SQL PostgreSQL 16 database `search_silo` on `redbuilt-websites:europe-west2:websites` over Private VPC `websites`/`websites-run`, `--memory=1Gi`, `GZipMiddleware(minimum_size=1024)` for uncapped 38 MB content packs, hardened `handoff_export.py`, and `SEARCH_SILO_CORS_ORIGINS` allowing `costsandcontracts.co.uk` and `costs-and-contracts-ibqp4epapq-nw.a.run.app`). Legacy `leadenrich-a2b9d` (`search-silo-api-lbrrkcqwvq-nw.a.run.app`) is deprecated (`403 BILLING_DISABLED`).
- **Automatic DB Recording of Every Search & Run (`GET /silo/runs`):** Every live `/serp`, `/audit`, `/site-audit`, `/research`, `/volumes`, `/serp-features`, `/backlinks`, `/ai/citations`, `/briefs`, `/silo/map`, `/silo/generate-page`, and `/silo/chat` call is automatically persisted to Cloud SQL PostgreSQL (`job_runs`, `serp_snapshots`, `serp_results`, `page_audits`, `site_content_briefs`, `site_silo_maps`) and queryable via `GET /silo/runs?own_domain=<domain>&limit=50` (limit `1..500`).
- **Read-Only HANDOFF.md Endpoints (`GET /silo/site/{own_domain}/handoff-map`, `GET /silo/site/{own_domain}/handoff-pages/{page_id}`, `GET /silo/site/{own_domain}/handoff-bundle.zip`):** serve the lightweight site-wide `content_map` summary (with priority counts and `handoff_problems`), individual page case payloads (optional `?country=<code>` filter), and the 1-click ZIP bundle containing `content_map.json` plus all `page-*.json` files directly from stored briefs and audits without inventing `first_party_evidence` (live Costs & Contracts bundle verified `1,048,846` bytes, `282` files: `content_map.json` + `281` `page-*.json`, `0` problems).
- **End-to-End 1-File ZIP Handoff Workflow (Search Silo -> Waterfall):**
  1. **Produce ZIP in Search Silo:** fetch `GET /silo/site/{own_domain}/handoff-bundle.zip` (or run `python -m search_silo export-handoff --own-domain <DOMAIN> --zip <PATH.zip>` alongside `--out <DIR>`).
  2. **Bridge / Download in Waterfall:** Waterfall exposes `GET /v2/handoff/bundle.zip` on both Local (`:8088`) and Cloud Run Waterfall servers, wired to Waterfall Studio's **Download All (ZIP)** button (`#btn_download_handoff_zip`).
  3. **Run Offline Pipeline (1 command):** `python scripts/local_run_offline_pipeline.py --handoff-zip <PATH.zip> [--handoff-page-id <SLUG>]` (or `Start-LocalSEOStack.ps1 -Mode Pipeline -HandoffZip <PATH.zip> [-HandoffPageId <SLUG>]`).
  4. **Read-Only GCS ZIP Export:** `python waterfall-content-os/waterfall-content-os/scripts/search_silo_pages.py export-zip <project> --out <PATH.zip>`.
- **Cloud SQL Seed Job (`search-silo-seed`):** Idempotent Cloud Run Job (`python -m search_silo.seed_pack --force`) loading the full Costs & Contracts research bundle (`25,174` keywords, `281` briefs, `377` SERPs, `358` AI answers, `2,868` competitor audits, `1,522` uncapped leaderboard domains). Validate live anytime via `python scripts/validate_cloud_search_silo.py` (or pass `--check-handoff` to also verify `/handoff-map` and `/handoff-pages/{first_page_id}`).
- **Studio UI (`GET /` -> `search_silo/web/studio.html`):** served with `Cache-Control: no-store`. Features accessible landmarks (`<main>`, `role="tablist"` / `role="tab"`, `aria-live` status/logs, labelled controls), strict XSS escaping (`escapeHtml` + delegated `data-action` handlers with zero inline `on*=` attributes), `sessionStorage`-only token persistence (never `localStorage`), `res.ok` checks before `res.json()`, hardened `try/catch`/`finally` handlers, and surfacing of `fallback_reason` when Langflow falls back. Defaults the model selector to **`gemini-4-carbon`**, and includes the **`HANDOFF Export & DB Runs`** tab (`data-view="handoff"`) for inspecting the read-only HANDOFF map (priority/search filters, problem badges, per-page JSON downloads, and the **"Download All (ZIP)"** button `data-action="download-handoff-zip"` hitting `GET /silo/site/{own_domain}/handoff-bundle.zip`) alongside the Cloud SQL `job_runs` audit log.
- **Live OAuth Broker & Popup Auth Flow (`/oauth/start/{service}`, `/oauth/receive`, `/oauth/{family}/callback`):**
  - `GET /oauth/start/webui_admin` (button: **Sign in with Google (Choose Any Email)**) initiates Google OAuth 2.0 (`prompt=select_account`) using HMAC-signed `silo_oauth_state` / `silo_oauth_svc` cookies.
  - For Google services (`webui_admin`, `google_search_console`, `google_ads`) when using env-configured `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` (`source == "env"`), `SESSION_SECRET_KEY`, and an active broker (`OAUTH_BROKER_BASE_URL` / `OAUTH_BROKER_URL`, e.g. `https://project-collector-oauth-broker-lbrrkcqwvq-uc.a.run.app`; defaulted in non-production and set explicitly in Cloud Run production), the redirect URI targets `<broker>/oauth/google/callback` with HMAC-signed state encoding `return_url=<PUBLIC_BASE_URL>/oauth/receive`. The broker forwards `?payload=...&state=...` back to `/oauth/receive` (or `/oauth/receive/{service}`), which issues an HttpOnly HMAC-signed `silo_session` cookie (for `webui_admin`) or stores Fernet-encrypted OAuth tokens in Cloud SQL `cloud_credentials` (for GSC / Google Ads).
  - Direct OAuth clients saved in Cloud SQL `cloud_credentials` (or Bing / isolated projects without a broker) complete via `/oauth/{family}/callback`. Leave `ALLOWED_GOOGLE_EMAILS` unset to allow any verified Google account, or set a comma-separated allowlist. Machine callers can use `X-Silo-Token: $SEARCH_SILO_API_TOKEN` or `Authorization: Bearer $SEARCH_SILO_API_TOKEN`.
- **Multi-model fleet (`search_silo/fastapi_llm.py`, `/silo/models` & Studio selector):** connects to `STATELESS_LLM_PROXY_URL` (`STATELESS_LLM_PROXY_API_KEY`) without `max_tokens` throttling to expose 10 Top Flagship models (`gemini-4-carbon`, `gemini-4-neon`, `gemini-4-argon`, `claude-opus-5-5`, `deepseek-v4-pro`, `glm-5.4`, `glm-5.3`, `kimi-k3.1-pro`, `gpt-6.2-astra`, `qwen4-max`) and 11 Flash/Lite models (`gemini-4-hydrogen`, `deepseek-v4.1-flash`, `glm-5.3-flash`, `glm-5.3-flashx`, `claude-sonnet-5-5`, `claude-fable-5-2`, `dola-seed-2.0-lite`, `dola-seed-2.0-mini`, `kimi-k3.1-pro-highspeed`, `gpt-6.2-sol`, `qwen3.8-flash`), plus additional text frontier models from `/v1/models` and parallel `multi_model_citation_panel` benchmarking.
- **Vertex project guard:** `VERTEX_PROJECT=legalai-480809-eb863` (`VERTEX_LOCATION=global`, `GEMINI_SEARCH_MODEL=gemini-4-carbon` in Studio and live rev `00034-gqj`; `deploy-leadenrich.ps1` parameter default is `gemini-4-neon`, so pass `-GeminiSearchModel gemini-4-carbon`) is required for `gemini-4-*` Vertex models in `leadenrich-a2b9d` because `leadenrich-a2b9d` rejects Vertex AI calls with HTTP 403; isolated GCP projects default `VERTEX_PROJECT` to their own project ID in `deploy-leadenrich.ps1`.
- **Silo Mapping & Langflow fallback (`silo_mapper.py`, `/silo/map`, `/silo/chat`, `/silo/generate-page`):** `silo_mapper` builds 2027 SEO/GEO Silo Maps enriched by live providers and daily/monthly/USD `site_api_budgets` guardrails. Chat and page generation try Langflow v1.14.1 (`DEFAULT_LANGFLOW_FLOW_ID`, e.g. `e79c95f7-5dba-4b08-b9c6-514447949982`) with `model` passed as a `LanguageModelComponent-FLeYF` tweak; if Langflow is unset or errors, non-`gemini-4-*` models fall back to `fastapi_llm` (`stateless-llm-proxy`) and `gemini-4-*` models (or unconfigured proxy) fall back to keyless Vertex AI Gemini (`gemini_grounded`), surfacing `fallback_reason` in the response.
- **Cloud SQL Postgres backend (`search_silo/store.py`):** dual-backend `Store` supporting SQLite and PostgreSQL (`psycopg` / `psycopg2`), persisting all 17 tables with `site_domain` partitioning, `cloud_credentials` Fernet vault (dedicated `VAULT_ENCRYPTION_KEY`, never reusing `SEARCH_SILO_API_TOKEN`, plus separate `SESSION_SECRET_KEY`), `site_api_budgets`, `site_silo_maps`, `site_content_briefs`, `site_generated_pages`, and `job_runs`.
- **Routes:** `/health`, `/ui/config`, `/auth/login`, `/auth/google/callback`, `/auth/logout`, `/oauth/start/{service}`, `/oauth/receive`, `/oauth/receive/{service}`, `/oauth/{family}/callback`, `/providers`, `/serp`, `/audit`, `/site-audit`, `/research`, `/report`, `/report.html`, `/trends`, `/brief`, `/briefs`, `/geo/2027`, `/import/gsc`, `/import/bing`, `/volumes`, `/serp-features`, `/backlinks`, `/ai/access`, `/ai/ready`, `/ai/citations`, `/ai/report`, and Studio routes `/silo/providers`, `/silo/providers/keys`, `/silo/providers/oauth-client`, `/silo/providers/oauth-popup`, `/silo/providers/test`, `/silo/models`, `/silo/budgets`, `/silo/map`, `/silo/runs`, `/silo/site/{own_domain}/content-pack`, `/silo/site/{own_domain}/handoff-map`, `/silo/site/{own_domain}/handoff-pages/{page_id}`, `/silo/site/{own_domain}/handoff-bundle.zip`, `/silo/site/{own_domain}/pages`, `/silo/generate-page`, `/silo/chat`. Note: `openai_web_search` and `perplexity_sonar` are retired from Studio `/silo/providers` and `/silo/providers/test`.

## Multi-site config

The job runner reads one JSON file that lists any number of sites. See `sites.example.json` for a
complete example with `example.com` and `example.org`. The top level has `db`, `briefs_dir` and a
`sites` list. Each site has a `domain`, and can set its own engines, keywords, keyword file, country,
Search Console property, Bing site and steps.

Steps run in this order, whatever order the config lists them in:

`import_gsc`, `import_bing`, `site_audit`, `research`, `volumes`, `serp_features`, `backlinks`,
`ai_access`, `ai_citations`, `export_briefs`.

Each step reports one status: `ok`, `skipped` (no input), `not_configured` (no key, nothing invented),
or `error`. A failing step does not stop the later steps. The run exits with 1 if any step reported
`error`, and with 2 if the config is invalid.

## Built but not on the command line

- `IndexNow.submit` and `BingWebmaster.submit_urls` submit URLs. No command calls them yet.
- These provider methods have no caller yet: `DuckDuckGoInstantAnswer.answer`, Chrome UX Report `query`,
  Knowledge Graph `search`, Search Console `list_sites`, `list_sitemaps` and `inspect_url`, and Bing
  `rank_and_traffic`.

## What is not connected, and why

From the registry's `unavailable` list (`python -m search_silo status` prints it):

- **Google Custom Search JSON API.** Google discontinues it on 1 January 2027 and has closed it to new customers.
- **Bing Web Search API.** Microsoft retired it in August 2025. Bing results come through SerpApi instead.
- **Bing AI Performance (Copilot citations).** Dashboard only. Microsoft has not released an API.
- **DuckDuckGo results API.** Does not exist. Only the Instant Answer API is official.
- **Google Trends API.** Alpha, for approved testers only. It can be added when access is granted.
- **Copilot citation tracking.** Microsoft offers no API for Copilot citations. The reason is the same as for Bing AI Performance.

## Safety built in

- Pages, robots.txt files and sitemaps are fetched only from public http(s) addresses. Localhost,
  private networks and cloud metadata addresses are refused, on every redirect hop too.
- A sitemap on another host than the audited site is never fetched.
- API calls do not follow redirects, so keys cannot be forwarded to another host.
- Error text is stripped of anything that looks like a key before it is raised, stored or printed.
- Paid POST requests are not retried after a server error (they may already be billed).
- The HTTP API (`search_silo/api.py`) accepts either a signed Google OAuth `silo_session` cookie (via `/oauth/start/webui_admin`) or `X-Silo-Token` / `Authorization: Bearer <SEARCH_SILO_API_TOKEN>` on every route except `/health`, `/`, `/ui/config`, and `/auth/*` / `/oauth/*` sign-in routes. It isolates site data per `own_domain` via `db_path_for` (per-site SQLite files or `site_domain` partitioning in Cloud SQL Postgres).

## Verify against the live services

Every provider that needs a key was built against documentation and fake responses. After setting
keys, run one real call per configured provider and check the response shape:

```bash
python -m search_silo selfcheck --free-only     # only calls that cost nothing
python -m search_silo selfcheck                 # all configured providers (some calls are paid)
python -m search_silo selfcheck --only serper,gsc --json
```

`pass` means the live response has the shape the code expects, `warn` means usable but incomplete,
`fail` means the code and the live API disagree and that provider must be fixed before its data is
trusted. A provider without credentials is `skipped`, never `pass`.

## Known limits of the data model

- `search_silo/store.py` supports SQLite (default) and Cloud SQL PostgreSQL (`postgresql://` or `postgres://` via `SEARCH_SILO_DB` / `DATABASE_URL`).
- Keep one SQLite database file per site when using SQLite. The job runner, CLI (`--own-domain`), and HTTP API isolate per-site data automatically (`silo.db` becomes `silo.example.com.db` on SQLite, or partitions all tenant tables by `site_domain` in PostgreSQL / Cloud SQL).
- One database can hold several countries. `report`, `html-report` and `export-briefs` take `--country`; without it, keyword gaps are listed per country and a brief says which country it used.
- Trends compare two snapshots only when the same provider produced both.
- Search volume `cpc` is in USD from DataForSEO and in the account currency from Google Ads.
- DNS is checked before each fetch, not pinned for the connection.

## Limits & remaining upstream blockers

- **Upstream provider verification:** only page audit, AI crawler access, AI readiness, DuckDuckGo Instant Answer, and Studio's Vertex/proxy wiring have been exercised beyond mock tests; keyed providers (`serper`, `serpapi`, `brave`, `gsc`, `bing`, `pagespeed`, `open_pagerank`, `dataforseo`, `google_ads`) still need live verification (`python -m search_silo selfcheck` or Studio `POST /silo/providers/test`).
- **GCP project Vertex AI restriction:** `leadenrich-a2b9d` returns HTTP 403 on Vertex AI calls, so `VERTEX_PROJECT=legalai-480809-eb863` is required for `gemini-4-carbon` and other `gemini-4-*` models.
- **Third-party & platform limits:** DataForSEO is paid per request (12 req/min live cap); Google Ads Keyword Planner needs a non-test account for real volume; Bing AI Performance / Copilot citations have no API.
- `python -m search_silo.selfcheck --free-only` (or `python -m search_silo selfcheck --free-only`): includes keyless `ddg`, `gsc`, `fastapi_llm` (`/models`), and `langflow` (`/health`) probes; `--json` outputs the full report and exits `1` when any check fails.
- **Open review items:** see `docs/REVIEW_2026-12-27.md` (M3 plain CLI isolation, L10 robots matching, and T1-T11 regression tests have since been implemented; live verification of keyed upstream SEO providers remains open).
- **Manual deployments:** nothing deploys automatically on commit; run `deploy-redbuilt-websites.ps1` or explicit `gcloud` commands (see `docs/DEPLOY.md`).

## Unified Local PC Stack (Zero GCP)

Run Search Silo (`127.0.0.1:8081`) offline alongside Root SEO/GEO (`127.0.0.1:8080`) and Waterfall Content OS v2 (`127.0.0.1:8082`, exposing `POST /v2/site-discovery` and `GET /v2/local-graphs`) from the repository root with zero GCP, zero external network, and zero paid API calls:

```powershell
# Workstation diagnostics (Python, packages, loopback ports, SQLite temp check, pytest.ini)
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Doctor -Json
# or directly: python scripts/local_doctor.py --json

# Offline 3-app readiness check (Search Silo + Root API + Waterfall /v2/site-discovery & /v2/local-graphs)
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Check -Json
# or directly: python scripts/run_local_stack.py --check --json

# 3-app local E2E bridge check (Search Silo brief -> Waterfall synthesis -> Root SEO/GEO validation)
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bridge -Json
# or directly: python scripts/run_local_stack.py --bridge-check --json
# standalone bridge CLI: python scripts/local_bridge_e2e.py --json
# verify Search Silo <-> Waterfall HANDOFF roundtrip (/handoff-map & /handoff-pages):
python scripts/local_bridge_e2e.py --check-handoff --json

# Waterfall GCS read-only HANDOFF runner (--dry-run is the default; pass -Go to write outputs)
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Handoff -Project <project>

# Offline 4-stage pipeline from a downloaded Search Silo HANDOFF page-*.json or 1-file handoff-bundle.zip
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Pipeline -HandoffFile <path>
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Pipeline -HandoffZip <PATH.zip> [-HandoffPageId <SLUG>]
# or directly:
python scripts/local_run_offline_pipeline.py --handoff-file <page-*.json>
python scripts/local_run_offline_pipeline.py --handoff-zip <PATH.zip> [--handoff-page-id <SLUG>]
# Read-only GCS ZIP export:
python waterfall-content-os/waterfall-content-os/scripts/search_silo_pages.py export-zip <project> --out <PATH.zip>

# Launch all 3 services locally / check live status
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Serve
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Status -Json
```

## Tests

From `search-silo/`, `python -m unittest discover -s tests` runs the test suite offline (HTTP transport and page fetchers are faked). From the repository root, `python -m pytest search-silo/tests/ -q` runs the full pytest suite without needing `PYTHONPATH`.

## Documentation

- `docs/SETUP.md`: service account, secrets, and every environment variable the code reads.
- `docs/PROVIDERS.md`: each provider, its endpoint, and what its file header says was verified.
- `docs/DATABASE.md`: every table, its columns, and which command or job step writes it.
- `docs/DEPLOY.md`: running the job on Cloud Run with a schedule.
