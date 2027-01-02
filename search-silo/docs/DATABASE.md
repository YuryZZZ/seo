# Database

`search_silo/store.py` implements a dual-backend `Store` supporting **SQLite** (default, stdlib `sqlite3`) and **PostgreSQL / Cloud SQL** (`postgresql://` or `postgres://` DSN via `psycopg` or `psycopg2`). The schema lives in `SCHEMA` / `SCHEMA_POSTGRES` in `search_silo/store.py`, and `docs/schema_postgres.sql` defines the exact same **17 tables**, `site_domain` columns, composite primary keys, and indexes for PostgreSQL / Cloud SQL.

## Backend & tenant isolation

- **SQLite (default):** Set `--db` or `SEARCH_SILO_DB` (default `search_silo.db`). The CLI (`--own-domain`), HTTP API (`store_for`), and job runner (`jobs.db_path_for`) create one SQLite file per site:
  - `"data/silo.db"` for `example.com` becomes `data/silo.example.com.db`.
  - `"{domain}"` placeholders are replaced with the normalized domain (e.g. `data/{domain}.db`).
- **Cloud SQL PostgreSQL:** Set `SEARCH_SILO_DB` (or `DATABASE_URL`) to a `postgresql://` or `postgres://` DSN. `db_path_for` keeps the single DSN (unless `{domain}` is present) and `Store` isolates every tenant table by `site_domain` (`scope_domain()`).
- **Schema initialization & migrations:** `Store.__init__` automatically creates missing tables, adds `site_domain` / `job_runs` columns, upgrades legacy primary keys on `keywords` and `keyword_volumes`, and creates all `_SITE_INDEXES`.

- **CLI commands that do not open the database:** `status`, `audit`, `ai-access`, `ai-ready`, `logs`, `site-audit` without `--save`, and `serp` without `--save`.
- **Automatic HTTP API recording (`search_silo/api.py`):** Live API routes automatically record runs into `job_runs` (via `_record_run_safe` / `Store.record_run`) and persist results into `serp_snapshots`/`serp_results` or `page_audits`:
  - `GET /serp` persists SERP snapshots and records a `serp` run in `job_runs` **even when `save=false`** (`save=true` additionally enforces `own_domain` validation).
  - `GET /audit` persists `page_audits` and records a `page_audit` run; `GET /site-audit` records a `site_audit` run (and persists `page_audits` when `save=true`).
  - `POST /research`, `POST /volumes`, `POST /serp-features`, `POST /backlinks`, `POST /ai/citations`, `POST /briefs` (`export_briefs`), `POST /silo/map` (`silo_map`), `POST /silo/generate-page` (`generate_page`), and `POST /silo/chat` (`silo_chat`, Langflow path) all record into `job_runs`.
  - Query recorded runs anytime via `GET /silo/runs?own_domain=<domain>&limit=50` (max `500`).

## Core SEO & AI visibility tables

### `keywords`
Keywords you research or imported from Search Console. Stored lower case.

| Column | Type | Notes |
|---|---|---|
| `keyword` | TEXT | Part of primary key |
| `country` | TEXT | Default `'gb'`. Part of primary key |
| `source` | TEXT | `'research'` or `'gsc'` |
| `added_at` | TEXT / TIMESTAMPTZ | UTC ISO-8601 |
| `site_domain` | TEXT | Default `''`. Part of primary key |

Primary key: `(keyword, country, site_domain)`. Index: `ix_keywords_site(site_domain, country)`.

Written by: `research`, `import-gsc`, and `jobs` (`research`, `import_gsc`).

### `serp_snapshots`
One row per keyword, country, engine, and run.

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER / BIGSERIAL | Primary key |
| `keyword` | TEXT | Lower case |
| `country` | TEXT | |
| `engine` | TEXT | `google`, `bing`, `duckduckgo`, `brave`, `yahoo`, `yandex`, `baidu`, `naver` |
| `provider` | TEXT | `serper`, `serpapi`, `brave`, or `none` |
| `status` | TEXT | `ok`, `not_configured`, `not_supported`, or `error` |
| `detail` | TEXT | Message for non-ok status |
| `extras_json` | TEXT / JSONB | JSON: `people_also_ask` and `related_searches` |
| `fetched_at` | TEXT / TIMESTAMPTZ | UTC time |
| `site_domain` | TEXT | Default `''` |

Index: `ix_serp_snapshots_site(site_domain, keyword, country, engine)`.
Written by: CLI `serp --save`, `research`, HTTP `GET /serp` (even when `save=false`), `silo_mapper` live research, and `seed_pack.py`.

### `serp_results`
Ranked organic results for a snapshot.

| Column | Type | Notes |
|---|---|---|
| `snapshot_id` | INTEGER / BIGINT | References `serp_snapshots(id)` |
| `position` | INT | Part of primary key |
| `url` | TEXT | |
| `domain` | TEXT | Normalized host name |
| `title` | TEXT | |
| `snippet` | TEXT | |

Primary key: `(snapshot_id, position)`. Index: `ix_serp_results_domain(domain)`.

### `page_audits`
One row per audited URL (`data_json` keeps the full audit payload).

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER / BIGSERIAL | Primary key |
| `url` | TEXT | Indexed (`ix_page_audits_url`) |
| `domain` | TEXT | |
| `status` | TEXT | `ok`, `blocked_by_robots`, `blocked_unsafe_url`, `fetch_error`, or `http_error` |
| `status_code` | INT | HTTP status |
| `word_count`, `title_length`, `meta_description_length`, `h2_count`, `h3_count`, `images`, `images_missing_alt`, `internal_links`, `external_links`, `tables`, `lists`, `videos` | INT | Structural page metrics |
| `has_author`, `has_open_graph` | INT / BOOLEAN | |
| `schema_types_json` | TEXT / JSONB | JSON list of Schema.org types |
| `date_published`, `date_modified` | TEXT | |
| `data_json` | TEXT / JSONB | Full audit JSON |
| `fetched_at` | TEXT / TIMESTAMPTZ | UTC time |

Written by: `research` (when not audited in the last 7 days), `site-audit --save`, `site_audit` job step, HTTP `GET /audit`, HTTP `GET /site-audit?save=true`, and `seed_pack.py`.

### `page_speed`
PageSpeed Insights results (`id`, `url`, `strategy`, `lab_performance_score`, `field_data_available`, `field_p75_json`, `fetched_at`). Written by `research --page-speed`.

### `domain_metrics`
Historical domain-level authority/backlink metrics (`domain`, `source`, `metric`, `value`, `fetched_at`), PK `(domain, source, metric, fetched_at)`. Written by `research` (`open_pagerank`), `backlinks`, and `silo_mapper`.

### `owned_metrics`
Search Console and Bing Webmaster rows for your own site (`id`, `site`, `source`, `start_date`, `end_date`, `query`, `page`, `date`, `clicks`, `impressions`, `ctr`, `position`, `pulled_at`, `site_domain`).
Indexes: `ix_owned_metrics(site, source, query)` and `ix_owned_metrics_site(site_domain, site, source)`.
Re-pulling the same `(site, source, start_date, end_date, site_domain)` window replaces prior rows so totals are never double counted.

### `keyword_volumes`
Monthly search volume per keyword, country, provider, and `site_domain` (`keyword`, `country`, `source`, `avg_monthly_searches`, `competition`, `cpc`, `monthly_json`, `fetched_at`, `site_domain`).
Primary key: `(keyword, country, source, site_domain)`. Index: `ix_keyword_volumes_site(site_domain, country, keyword)`.

### `serp_features`
SERP feature presence per keyword (`id`, `keyword`, `country`, `ai_overview_present`, `own_cited_in_ai_overview`, `featured_snippet_domain`, `organic_own_position`, `data_json`, `fetched_at`, `site_domain`).
Index: `ix_serp_features_site(site_domain, keyword, country)`.

### `ai_answers`
Answer-engine responses (`id`, `query`, `engine`, `provider`, `status`, `answer`, `fetched_at`, `site_domain`).
Index: `ix_ai_answers_site(site_domain, query, engine)`.
Written by `ai-citations`, `silo_mapper` (Vertex Gemini Grounded + `fastapi_llm` multi-model council), and `ai_citations` job step.

### `ai_citations`
Cited URLs per AI answer (`answer_id` -> `ai_answers(id)`, `position`, `url`, `domain`, `is_own`), PK `(answer_id, position)`. Index: `ix_ai_citations_domain(domain)`.

---

## Studio, Queue, Vault & Budget tables

### `job_runs`
On-demand job queue polled by `python -m search_silo.jobs --poll-queue`, plus automatic HTTP API audit log (`Store.record_run`) queried by `GET /silo/runs?own_domain=<domain>`.

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER / BIGSERIAL | Primary key |
| `site_domain` | TEXT | Default `''` |
| `steps_json` | TEXT | JSON list of steps (default `'[]'`) |
| `status` | TEXT | Default `'queued'` (`'ok'` for recorded API runs) |
| `detail` | TEXT | JSON/text run summary (truncated to 8,000 chars) |
| `created_at` | TEXT / TIMESTAMPTZ | |
| `started_at`, `finished_at` | TEXT / TIMESTAMPTZ | |

Index: `ix_job_runs_status(status, site_domain)`.
Written by: `enqueue_job`, `jobs.py`, `seed_pack.py` (`cloud_seed_ingest`), and automatic `api.py` recording on `GET /serp`, `GET /audit`, `GET /site-audit`, `POST /research`, `/volumes`, `/serp-features`, `/backlinks`, `/ai/citations`, `/briefs`, `/silo/map`, `/silo/generate-page`, and `/silo/chat`.

### `site_silo_maps`
Persisted 2027 SEO/GEO Silo Maps created by `silo_mapper.build_silo_map` (`POST /silo/map`).
Columns: `id`, `site_domain`, `brand_name`, `country`, `schema_version`, `services_json`, `silo_map_json`, `created_at`. Index: `ix_site_silo_maps_domain(site_domain, created_at)`.

### `site_content_briefs`
Site-scoped research briefs + 2027 GEO packets (`id`, `site_domain`, `keyword`, `country`, `slug`, `brief_json`, `geo_2027_json`, `updated_at`). Index: `ix_site_content_briefs_lookup(site_domain, keyword, country)`.

### `cloud_credentials`
Fernet AES-encrypted (dedicated `VAULT_ENCRYPTION_KEY`, never reusing `SEARCH_SILO_API_TOKEN`; supports `VAULT_LEGACY_KEYS` rotation) API keys, OAuth clients (`google`, `bing`), and refreshed OAuth tokens (`google_search_console`, `google_ads`, `bing`), managed by `search_silo/cloud_vault.py`.
Columns: `section`, `name`, `cipher_text`, `updated_at`. Primary key: `(section, name)`.

### `site_api_budgets`
Atomic daily, monthly, and global USD spend/call guardrails enforced by `Store.check_and_consume_budget` (`silo_mapper`, `/silo/budgets`).
Columns: `site_domain`, `provider`, `day_utc`, `calls_used`, `daily_cap`, `updated_at`. Primary key: `(site_domain, provider, day_utc)`.
Global cap rows use `site_domain='__global__'` (per-provider / `__usd__` micro-USD cap) and `site_domain='_global'` (`_all` daily / `_all_monthly` monthly caps).

### `site_generated_pages`
Publication-ready Markdown + embedded 2027 JSON-LD pages produced by `/silo/generate-page` (via Langflow v1.14.1, `fastapi_llm`, or Vertex AI `gemini_grounded`).
Columns: `id`, `site_domain`, `slug`, `keyword`, `title`, `markdown_body`, `jsonld_json`, `flow_id`, `langfuse_trace_id`, `created_at`. Index: `ix_site_generated_pages_domain(site_domain, slug)`.

---

## Live Cloud SQL PostgreSQL 16 Deployment (`redbuilt-websites`)

Active production persistence runs on **Cloud SQL PostgreSQL 16** in GCP project `redbuilt-websites` (`europe-west2`), deployed via `search-silo/deploy-redbuilt-websites.ps1`:

- **Instance & Database:** `redbuilt-websites:europe-west2:websites`, database `search_silo` (Private VPC `websites`, subnet `websites-run`, `--vpc-egress=private-ranges-only`).
- **Credentials & Service Account:** DSN stored in Secret Manager (`seo-silo-db-dsn` -> `SEARCH_SILO_DB`); accessed by service account `costs-and-contracts@redbuilt-websites.iam.gserviceaccount.com`.
- **Seed Job (`search-silo-seed`):** Idempotent Cloud Run Job running `python -m search_silo.seed_pack --force` from `search_silo/seed_data/costs_contracts_seed_bundle.json.gz`. Populated Costs & Contracts dataset:
  - `25,174` keywords
  - `281` briefs (`site_content_briefs`)
  - `377` SERPs (`serp_snapshots`)
  - `358` AI answers (`ai_answers`)
  - `2,868` competitor audits (`page_audits`)
  - `1,522` uncapped leaderboard domains

---

## `HANDOFF.md` Export (`export-handoff` CLI & Read-Only API)

`search_silo/handoff_export.py` builds validated `HANDOFF.md` / `brief.schema.json`-compliant export bundles strictly from persisted `Store` tables (`site_content_briefs`, `site_silo_maps`, `serp_snapshots`, `serp_results`, `page_audits`, `ai_answers`, `ai_citations`, `owned_metrics`) with zero local filesystem reads and zero paid API calls, preserving `user_input.first_party_evidence` verbatim (`[]` when empty):

- **CLI (`export-handoff`):**
  ```bash
  python -m search_silo export-handoff --own-domain <domain> --out <dir> [--country <code>]
  ```
  Calls `handoff_export.build_handoff_bundle(...)`, writes `content_map.json` and `page-<page_id>.json` files into `--out`, prints a JSON summary (`total_pages`, `valid_pages`, `handoff_problems_count`, `files_written`), and exits `0` when `handoff_problems_count == 0` (or `1` if contract problems exist).
- **Read-Only HTTP API Endpoints (`search_silo/api.py`):**
  - `GET /silo/site/{own_domain}/handoff-map` (optional `?country=...`): returns the ordered (`high` -> `medium` -> `low`) summary map (`pages`, `counts`, `handoff_problems`).
  - `GET /silo/site/{own_domain}/handoff-pages/{page_id}` (optional `?country=...`): returns the single-page case payload (`_meta`, `user_input`, `research_brief`), or HTTP `404` if not found.
  - Both routes require API token or Studio session auth and are surfaced read-only in Search Silo Studio (`HANDOFF Export & DB Runs` tab) and Waterfall bridge (`GET /v2/handoff/map`, `GET /v2/handoff/page`).
