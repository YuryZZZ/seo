# Deploying Search Silo on Cloud Run & Cloud SQL

`search-silo` deploys as:
1. **`search-silo-api`** (Cloud Run Service): FastAPI HTTP API + Search Silo Studio UI (`search_silo/web/studio.html`), OAuth broker popup login, encrypted Cloud SQL vault, `silo_mapper`, `fastapi_llm` fleet proxy, and Langflow 1.14.1 content generation.
2. **`search-silo-jobs`** (Cloud Run Job): Scheduled batch runner (`python -m search_silo.jobs --config /config/sites.json`) plus a lightweight queue-poll trigger (`--poll-queue`).
3. **Cloud SQL PostgreSQL**: Persistent multi-tenant backend (`SEARCH_SILO_DB=postgresql://...`) shared across API and Jobs via `site_domain` partitioning and `docs/schema_postgres.sql`.

**Nothing in this repository deploys automatically on git commit.** Deployments run manually via `deploy-redbuilt-websites.ps1` (active production project `redbuilt-websites`) or explicit `gcloud` CLI commands.

---

## 1. Active Production Deployment: `redbuilt-websites` (`europe-west2`)

`redbuilt-websites` hosts both the **Costs & Contracts** web app (`costs-and-contracts`) and **Search Silo** (`search-silo-api` + `search-silo-seed`) sharing Cloud SQL PostgreSQL 16 instance `redbuilt-websites:europe-west2:websites` (Private VPC `websites`, subnet `websites-run`, dedicated database `search_silo`).

- **Live Service URL:** `https://search-silo-api-236059093063.europe-west2.run.app`
- **Live Revision:** `search-silo-api-00010-dwf` (`europe-west2`, includes hardened `handoff_export.py` and 1-click ZIP bundle export `GET /silo/site/{own_domain}/handoff-bundle.zip`)
- **Container Image:** `europe-west2-docker.pkg.dev/redbuilt-websites/costs-and-contracts/search-silo:latest` (`export-handoff` CLI — `python -m search_silo export-handoff` — plus `/silo/site/{own_domain}/handoff-map`, `/silo/site/{own_domain}/handoff-pages/{page_id}`, `/silo/site/{own_domain}/handoff-bundle.zip`, and `/silo/runs` are baked into the deployed container image shared by `search-silo-api` & `search-silo-seed`). Studio's `HANDOFF Export & DB Runs` tab exposes **"Download All (ZIP)"** (`data-action="download-handoff-zip"`), and the live Costs & Contracts bundle is verified at `1,048,846` bytes (`282` files: `content_map.json` + `281` `page-*.json`, `0` problems).
- **Service Account:** `costs-and-contracts@redbuilt-websites.iam.gserviceaccount.com`
- **Secret Manager Secrets:** `seo-silo-db-dsn`, `seo-silo-api-token`, `seo-silo-vault-key`, `seo-silo-session-secret`, `seo-silo-sites-config`
- **Cloud Run Sizing & Compression:** `--memory=1Gi`, `--timeout=300`, `GZipMiddleware(minimum_size=1024)` enabled in `search_silo/api.py` so the uncapped `37.9 MB` `/content-pack` payload streams cleanly under Cloud Run's 32 MiB HTTP/1.1 response limit.
- **CORS:** `SEARCH_SILO_CORS_ORIGINS` allows `https://costs-and-contracts-ibqp4epapq-nw.a.run.app`, `https://www.costsandcontracts.co.uk`, and `https://costsandcontracts.co.uk`.
- **Canonical OAuth & Briefs Env:** `PUBLIC_BASE_URL=https://search-silo-api-236059093063.europe-west2.run.app` (ensures Studio displays exact HTTPS `redbuilt-websites` OAuth redirect URIs) and `SEARCH_SILO_BRIEFS_PREFIX=gs://redbuilt-websites-search-silo/costs-and-contracts/`.
- **Coexisting Scheduled Runner in `redbuilt-websites`:** `search-silo` (`search-silo-app:v14`, `https://search-silo-ibqp4epapq-nw.a.run.app`) + Cloud Run Job `search-silo-run` + Cloud Scheduler `search-silo-hourly` (`3 * * * *`, `ENABLED`, verified `COMPLETE: 1 / 1` hourly).
- **Optional Provider Secrets Already in `redbuilt-websites` Secret Manager:** `search-silo-bing-webmaster-api-key`, `search-silo-brave-search-api-key`, `search-silo-google-api-key`, `search-silo-google-client`, `search-silo-gemini-api-key`, `search-silo-deepseek-api-key`, `search-silo-openai-api-key`, `search-silo-perplexity-api-key`, `search-silo-stateless-llm-proxy-api-key`, `search-silo-apify-token`. *(Grant `roles/secretmanager.secretAccessor` to `costs-and-contracts@redbuilt-websites.iam.gserviceaccount.com` or save keys in the encrypted Studio Cloud SQL vault to enable them inside `search-silo-api`.)*

```powershell
# Build image, deploy search-silo-api, and update search-silo-seed job
.\search-silo\deploy-redbuilt-websites.ps1

# Deploy without rebuilding and execute the Cloud SQL seed job
.\search-silo\deploy-redbuilt-websites.ps1 -SkipBuild -RunSeed

# End-to-end live Cloud Run + Cloud SQL validation (zero secrets printed)
.\venv\Scripts\python.exe scripts/validate_cloud_search_silo.py

# Validate live Cloud Run + Cloud SQL + HANDOFF endpoints (/handoff-map & /handoff-pages/{first_page_id})
.\venv\Scripts\python.exe scripts/validate_cloud_search_silo.py --check-handoff

# Verify Search Silo <-> Waterfall HANDOFF roundtrip (against local or live URLs)
.\venv\Scripts\python.exe scripts/local_bridge_e2e.py --check-handoff --json

# Run a downloaded page-*.json from the HANDOFF ZIP bundle through the offline 4-stage pipeline
pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Pipeline -HandoffFile <path>
# or directly: .\venv\Scripts\python.exe scripts/local_run_offline_pipeline.py --handoff-file <page-*.json>
```

---

## 2. Legacy deployment script (`deploy-leadenrich.ps1` — Deprecated)

> **Note:** Legacy GCP project `leadenrich-a2b9d` is currently blocked by `403 BILLING_DISABLED`. Use `deploy-redbuilt-websites.ps1` above for active deployments.

`deploy-leadenrich.ps1` builds the container image (`Dockerfile`, Python 3.12 + `psycopg[binary]`), provisions Artifact Registry, creates the Cloud SQL database, uploads `sites.json` to Secret Manager, auto-provisions `seo-silo-vault-key` (`VAULT_ENCRYPTION_KEY`) and `seo-silo-session-secret` (`SESSION_SECRET_KEY`) if absent, binds Secret Manager secrets, deploys `search-silo-jobs`, configures two Cloud Scheduler jobs, and optionally deploys `search-silo-api` (`-DeployApi`).

### Deploying to `leadenrich-a2b9d` (live production project)

```powershell
$env:GCP_PROJECT = "leadenrich-a2b9d"
$env:CLOUD_SQL_INSTANCE = "<your-cloud-sql-instance>"
.\deploy-leadenrich.ps1 -SitesConfig .\sites.json -DeployApi
```

When `-Project` is `"leadenrich-a2b9d"`:
- **Live revision:** `search-silo-api-00034-gqj` (`https://search-silo-api-lbrrkcqwvq-nw.a.run.app`, region `europe-west2`).
- **`VERTEX_PROJECT`** defaults to **`legalai-480809-eb863`** (`VERTEX_LOCATION=global`) because `leadenrich-a2b9d` rejects Vertex AI calls with HTTP 403.
- **`GEMINI_SEARCH_MODEL`** in Studio UI/chat/page generation defaults to **`gemini-4-carbon`** (pass `-GeminiSearchModel gemini-4-carbon` when invoking `deploy-leadenrich.ps1`, whose parameter defaults to `gemini-4-neon`).
- **Studio UI caching:** `GET /` serves `search_silo/web/studio.html` with `Cache-Control: no-store`.
- **`LANGFLOW_URL`** defaults to `https://langflow-v2-30591337479.us-central1.run.app` (`DEFAULT_LANGFLOW_FLOW_ID=e79c95f7-5dba-4b08-b9c6-514447949982`).
- **`STATELESS_LLM_PROXY_URL`** defaults to `https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1`.
- **`PUBLIC_BASE_URL`** defaults to `https://search-silo-api-lbrrkcqwvq-nw.a.run.app`.
- **`OAUTH_BROKER_BASE_URL`** (used by `cloud_vault.py` when `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` come from env): `deploy-leadenrich.ps1` sets this explicitly to `https://project-collector-oauth-broker-lbrrkcqwvq-uc.a.run.app` when `-Project` is `leadenrich-a2b9d` (and guards against pointing other projects at the `leadenrich-a2b9d` broker).
- **Dedicated vault & session secrets:** `deploy-leadenrich.ps1` binds `VAULT_ENCRYPTION_KEY` (`seo-silo-vault-key` or `-VaultEncryptionKeySecret`) and `SESSION_SECRET_KEY` (`OAUTH_STATE_SIGNING_KEY` or `seo-silo-session-secret`), never reusing `seo-silo-api-token`. If migrating existing `cloud_credentials` rows encrypted under an older key, also set `VAULT_LEGACY_KEYS`. *(Pre-deploy note: live `00034-gqj` does not yet have `VAULT_ENCRYPTION_KEY`, `OAUTH_BROKER_BASE_URL`, `SEARCH_SILO_ENV=production`, or `TRUSTED_PROXY_HOSTS` bound; ensure `seo-silo-vault-key` exists in Secret Manager and redeploy via `deploy-leadenrich.ps1` or `gcloud run services update` before enforcing strict vault mode.)*

### Deploying to an isolated GCP project (cross-project guard)

For any project other than `leadenrich-a2b9d`, `deploy-leadenrich.ps1` sets `VERTEX_PROJECT=$Project` (unless `-VertexProject` is given) and **fails fast** if `-LangflowUrl`, `-FastapiLlmUrl`, `-PublicBaseUrl`, or `-DefaultLangflowFlowId` are omitted or point to `leadenrich-a2b9d`:

```powershell
.\deploy-leadenrich.ps1 `
  -Project my-seo-project `
  -SqlInstance my-pg-instance `
  -SitesConfig .\sites.json `
  -LangflowUrl https://langflow.my-domain.run.app `
  -FastapiLlmUrl https://llm-proxy.my-domain.run.app/v1 `
  -PublicBaseUrl https://search-silo-api.my-domain.run.app `
  -DefaultLangflowFlowId "<your-flow-uuid>" `
  -DeployApi
```

Use `-DryRun` to verify resolved settings before mutating any GCP resources.

---

## 2. Cloud SQL PostgreSQL persistence

`search_silo/store.py` natively supports PostgreSQL (`psycopg[binary]>=3.2` in `requirements.txt`).

1. Store the Cloud SQL DSN in Secret Manager as `seo-silo-db-dsn` (`postgresql://USER:PASSWORD@/search_silo?host=/cloudsql/PROJECT:REGION:INSTANCE`).
2. Attach the Cloud SQL instance via `--set-cloudsql-instances="$PROJECT:$REGION:$INSTANCE"` and bind `SEARCH_SILO_DB=seo-silo-db-dsn:latest`.
3. `Store` initializes all 17 tables and indexes idempotently at startup, or you can pre-apply `docs/schema_postgres.sql` with `psql`.
4. All tenant tables (`keywords`, `serp_snapshots`, `serp_features`, `ai_answers`, `owned_metrics`, `keyword_volumes`, `job_runs`, `site_silo_maps`, `site_content_briefs`, `site_api_budgets`, `site_generated_pages`) are partitioned by `site_domain`.

---

## 3. Manual `gcloud` steps (reference)

```bash
PROJECT=your-gcp-project-id
REGION=europe-west2
SA="seo-search-silo@$PROJECT.iam.gserviceaccount.com"
IMAGE="$REGION-docker.pkg.dev/$PROJECT/search-silo/jobs:latest"

# 1. Sites config secret
gcloud secrets create seo-silo-sites-config --data-file=sites.json --replication-policy=automatic --project=$PROJECT

# 2. Build container image
gcloud artifacts repositories create search-silo --repository-format=docker --location=$REGION --project=$PROJECT
gcloud builds submit --tag "$IMAGE" --project=$PROJECT

# 3. Cloud Run Job (with Cloud SQL + Secret Manager)
gcloud run jobs create search-silo-jobs \
  --image="$IMAGE" --region=$REGION --project=$PROJECT --service-account="$SA" \
  --set-cloudsql-instances="$PROJECT:$REGION:<instance>" \
  --set-env-vars="^|^GCP_PROJECT=$PROJECT|VERTEX_PROJECT=legalai-480809-eb863|VERTEX_LOCATION=global|SEARCH_SILO_ENV=production" \
  --set-secrets="SEARCH_SILO_DB=seo-silo-db-dsn:latest,VAULT_ENCRYPTION_KEY=seo-silo-vault-key:latest,/config/sites.json=seo-silo-sites-config:latest"

# 4. Run once manually
gcloud run jobs execute search-silo-jobs --region=$REGION --project=$PROJECT --wait
```

---

## 4. Cloud Scheduler (daily sweep + 15-minute queue poll)

`deploy-leadenrich.ps1` configures two Cloud Scheduler HTTP jobs (UTC):
- **`search-silo-schedule`** (`$Schedule`, default `0 6 * * *` daily UTC): triggers `search-silo-jobs` for full site sweeps. *(Ensure live `leadenrich-a2b9d` is synced with `deploy-leadenrich.ps1` so `search-silo-schedule` runs daily at `0 6 * * *` rather than `*/15 * * * *`.)*
- **`search-silo-queue-poll`** (`$QueuePollSchedule`, default `*/15 * * * *`): overrides args to `python -m search_silo.jobs --config /config/sites.json --poll-queue`, checking Cloud SQL `job_runs` with **0 external API calls** when idle.

Pause either job with `gcloud scheduler jobs pause <job-name> --location=$REGION --project=$PROJECT`.
