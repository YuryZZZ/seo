# Setup

`search-silo` is project-independent. Set your own values per shell session or in Secret Manager; never commit real secrets to the repository.

> **Active Production Deployment vs. Deprecated Legacy Project:**
> - **Active (`redbuilt-websites`, `europe-west2`):** Live Cloud Run API runs at `https://search-silo-api-236059093063.europe-west2.run.app` (deployed via `deploy-redbuilt-websites.ps1` with service account `costs-and-contracts@redbuilt-websites.iam.gserviceaccount.com`, Cloud SQL `redbuilt-websites:europe-west2:websites` / database `search_silo`, and `GZipMiddleware(minimum_size=1024)` enabled in `search_silo/api.py`).
> - **Deprecated (`leadenrich-a2b9d`):** Legacy `leadenrich-a2b9d` (`search-silo-api-lbrrkcqwvq-nw.a.run.app`) is deprecated and blocked by `403 BILLING_DISABLED`. Do not deploy to `leadenrich-a2b9d`.

```powershell
$PROJECT = "redbuilt-websites" # or your own GCP project ID
$SA = "costs-and-contracts@$PROJECT.iam.gserviceaccount.com"
```

---

## 1. Keyless Google Auth (Search Console, Vertex AI & Google Ads)

1. Create a service account with no exported key file:
   `gcloud iam service-accounts create seo-search-silo --project $PROJECT`
2. Enable Search Console and Vertex AI APIs:
   `gcloud services enable searchconsole.googleapis.com aiplatform.googleapis.com --project $PROJECT`
3. In Google Search Console > Settings > Users and permissions, add `$SA` as a **Restricted** user (or sign in via Search Silo Studio's browser OAuth popup).
4. **Vertex AI configuration:** Set `VERTEX_PROJECT=$PROJECT` (e.g., `redbuilt-websites`) and `VERTEX_LOCATION=global`, and grant the Cloud Run service account `roles/aiplatform.user` on `$PROJECT`.
5. Local runs: `gcloud auth application-default login --impersonate-service-account $SA`.

Check: `python -m search_silo status` shows `google_search_console` and `gemini_grounded` configured.

---

## 2. Live OAuth Broker & Browser Popup Auth (Studio)

Search Silo Studio (`search_silo/web/studio.html`) supports browser popup authentication for:
- **`webui_admin`** (**Sign in with Google (Choose Any Email)**): issues an HMAC-signed HttpOnly `silo_session` cookie.
- **`google_search_console`**, **`google_ads`**, **`bing`**: stores Fernet-encrypted OAuth access/refresh tokens in Cloud SQL `cloud_credentials`.

How the flow works:
1. `GET /oauth/start/{service}` sets HMAC-signed `silo_oauth_state` and `silo_oauth_svc` cookies.
2. When `OAUTH_BROKER_BASE_URL` / `OAUTH_BROKER_URL` is configured with env-provided `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `SESSION_SECRET_KEY`, Google redirects to `<broker>/oauth/google/callback` with an HMAC-signed `state` containing `return_url=<PUBLIC_BASE_URL>/oauth/receive`, and the broker forwards `?payload=...&state=...` back to `/oauth/receive` (or `/oauth/receive/{service}`).
3. Direct OAuth clients saved in Cloud SQL (`POST /silo/providers/oauth-client`), Bing OAuth, or deployments without an OAuth broker (including `redbuilt-websites`) use `<PUBLIC_BASE_URL>/oauth/{family}/callback` directly (with `PUBLIC_BASE_URL=https://search-silo-api-236059093063.europe-west2.run.app` on `redbuilt-websites`).
4. Leave `ALLOWED_GOOGLE_EMAILS` unset to allow any verified Google account, or set a comma-separated allowlist.

---

## 3. Encrypted Cloud SQL Key Vault & Secret Manager

- **Cloud SQL Fernet Vault (`search_silo/cloud_vault.py`):** Studio's Connections tab encrypts API keys (`ALLOWED_KEY_NAMES`) and OAuth credentials in the `cloud_credentials` table using `VAULT_ENCRYPTION_KEY` (with read-only key rotation support via `VAULT_LEGACY_KEYS`, `VAULT_ENCRYPTION_KEY_PREV`, `VAULT_PREVIOUS_ENCRYPTION_KEY`, and `VAULT_PREVIOUS_ENCRYPTION_KEYS`). In production (`SEARCH_SILO_ENV=production`, `K_SERVICE`, `CLOUD_RUN_JOB`, or `SEARCH_SILO_STRICT_VAULT=1`), `VAULT_ENCRYPTION_KEY` fails closed if missing; locally, either set `VAULT_ENCRYPTION_KEY` / `SESSION_SECRET_KEY` or pass `SEARCH_SILO_ALLOW_DEV_VAULT=1` for dev-only fallback.
- **Required Secret Manager Secrets (`redbuilt-websites`):** `deploy-redbuilt-websites.ps1` binds these 5 Secret Manager secrets (zero hardcoded credentials):
  1. `seo-silo-db-dsn` -> `SEARCH_SILO_DB` (Cloud SQL PostgreSQL DSN)
  2. `seo-silo-api-token` -> `SEARCH_SILO_API_TOKEN` (bearer / `X-Silo-Token` credential)
  3. `seo-silo-vault-key` -> `VAULT_ENCRYPTION_KEY` (dedicated Fernet AES key)
  4. `seo-silo-session-secret` -> `SESSION_SECRET_KEY` (HMAC session & OAuth state signing key)
  5. `seo-silo-sites-config` -> `/config/sites.json` (mounted sites config for batch runs)
- **Secret Manager (PowerShell pipe, never written to disk):**

```powershell
$v = Read-Host "Serper API key" -AsSecureString
[System.Net.NetworkCredential]::new('', $v).Password | gcloud secrets create seo-silo-serper-api-key --data-file=- --replication-policy=automatic --project $PROJECT
```

- **Local `.env` loader (CLI / Jobs / Selfcheck only):** `envfile.py` reads `.env` (or `--env-file PATH` / `SEARCH_SILO_ENV_FILE`) and loads only `KNOWN_KEYS`. `search_silo.api` reads environment variables and the Cloud SQL `cloud_credentials` vault directly.

---

## 4. Environment Variables Reference

### Storage, Auth & Security
| Variable | Purpose |
|---|---|
| `SEARCH_SILO_DB`, `DATABASE_URL` | SQLite path (default `search_silo.db`) or Cloud SQL PostgreSQL DSN (`postgresql://...`) |
| `SEARCH_SILO_API_TOKEN` | Machine bearer / `X-Silo-Token` API credential |
| `VAULT_ENCRYPTION_KEY` | Dedicated secret for Fernet AES encryption in `cloud_credentials` (never reuse `SEARCH_SILO_API_TOKEN`) |
| `VAULT_LEGACY_KEYS`, `VAULT_ENCRYPTION_KEY_PREV`, `VAULT_PREVIOUS_ENCRYPTION_KEY` | Comma-separated previous vault keys for read-only key rotation |
| `SEARCH_SILO_STRICT_VAULT`, `SEARCH_SILO_ENV`, `SEARCH_SILO_ALLOW_DEV_VAULT` | Enforce fail-closed strict vault/production behavior (`SEARCH_SILO_ENV=production` in Cloud Run); optional dev-only fallback when non-strict |
| `SESSION_SECRET_KEY`, `OAUTH_STATE_SIGNING_KEY` | HMAC signing keys for `silo_session` and OAuth browser/broker state |
| `ALLOWED_GOOGLE_EMAILS` | Optional comma-separated Google email allowlist for Studio sign-in |
| `PUBLIC_BASE_URL` | Canonical public URL of `search-silo-api` for OAuth callbacks (set to `https://search-silo-api-236059093063.europe-west2.run.app` in `redbuilt-websites`) |
| `SEARCH_SILO_CORS_ORIGINS` | Comma-separated explicit non-wildcard `http(s)://` CORS origins allowed in production (in `redbuilt-websites`: `https://costs-and-contracts-ibqp4epapq-nw.a.run.app,https://www.costsandcontracts.co.uk,https://costsandcontracts.co.uk`); non-production allows localhost regex |
| `TRUST_PROXY_HEADERS`, `ALLOWED_PUBLIC_HOSTS` | Optional forwarded-host validation when `PUBLIC_BASE_URL` is unset |
| `OAUTH_BROKER_BASE_URL`, `OAUTH_BROKER_URL` | Optional OAuth broker base URL (legacy `leadenrich-a2b9d` broker is deprecated alongside `leadenrich-a2b9d` `403 BILLING_DISABLED`) |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google OAuth Web Client credentials (env fallback; can also be stored in `cloud_credentials`) |
| `MS_CLIENT_ID` / `BING_CLIENT_ID`, `MS_CLIENT_SECRET` / `BING_CLIENT_SECRET` | Microsoft/Bing OAuth Client credentials |

### Vertex AI, FastAPI LLM Fleet, Langflow & Observability
| Variable | Purpose |
|---|---|
| `VERTEX_PROJECT` | GCP project billed for keyless Vertex AI Gemini calls (`redbuilt-websites` in active production) |
| `VERTEX_LOCATION` | Vertex AI location (default `global`) |
| `GCP_PROJECT`, `GOOGLE_CLOUD_PROJECT` | Hosting GCP project ID (`redbuilt-websites`) |
| `GEMINI_SEARCH_MODEL` | Default Vertex/Gemini model (default `gemini-4-neon` in provider, `gemini-4-carbon` in Studio UI) |
| `STATELESS_LLM_PROXY_URL`, `STATELESS_LLM_PROXY_API_KEY` | FastAPI Frontier LLM Proxy base URL (`/v1`) and key (`fastapi_llm.py`) |
| `TRUSTED_PROXY_HOSTS`, `ALLOWED_EGRESS_HOSTS`, `ALLOWED_CREDENTIAL_HOSTS` | Allowlisted HTTPS egress hostnames for proxy/Langflow/Langfuse/broker |
| `LANGFLOW_URL`, `DEFAULT_LANGFLOW_FLOW_ID`, `LANGFLOW_API_KEY` | Langflow v1.14.1 endpoint, default flow UUID, and optional API key |
| `LANGFUSE_HOST` / `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Langfuse tracing host and keys |
| `SEARCH_SILO_BRIEFS_PREFIX` | GCS briefs prefix (default `gs://redbuilt-websites-search-silo/costs-and-contracts/` in `redbuilt-websites`) |
| `GCS_BRIEF_BUCKET`, `GCS_BRIEF_UPLOAD`, `SEARCH_SILO_BRIEFS_DIR` | Brief export directory and optional GCS upload bucket |

*(HTTP Transport: `search_silo/api.py` registers `GZipMiddleware(minimum_size=1024)` so responses `>= 1024` bytes, including the `37.9 MB` `/silo/site/{own_domain}/content-pack` payload, compress over the wire when `Accept-Encoding: gzip` is sent.)*

### SEO & Search API Keys and Budget Caps
| Variable | Purpose |
|---|---|
| `SERPER_API_KEY`, `SERPAPI_KEY`, `BRAVE_SEARCH_API_KEY` | Google and multi-engine SERPs (`serp`, `research`, `serp-features`, `silo_mapper`) |
| `BING_WEBMASTER_API_KEY`, `INDEXNOW_KEY` | Bing Webmaster owned data & IndexNow URL submission |
| `GOOGLE_API_KEY`, `OPEN_PAGERANK_API_KEY` | PageSpeed, CrUX, Knowledge Graph, and Open PageRank |
| `DATAFORSEO_LOGIN`, `DATAFORSEO_PASSWORD` | DataForSEO keyword volumes and backlinks |
| `GOOGLE_ADS_DEVELOPER_TOKEN`, `GOOGLE_ADS_CUSTOMER_ID`, `GOOGLE_ADS_LOGIN_CUSTOMER_ID`, `GOOGLE_ADS_API_VERSION` | Google Ads Keyword Planner volumes (default API `v26`) |
| `GEMINI_API_KEY`, `OPENAI_API_KEY`, `OPENAI_SEARCH_MODEL`, `PERPLEXITY_API_KEY`, `PERPLEXITY_MODEL` | Direct AI answer engine keys (CLI/fallback) |
| `SEARCH_SILO_GLOBAL_DAILY_BUDGET`, `SEARCH_SILO_GLOBAL_MONTHLY_CAP`, `SEARCH_SILO_GLOBAL_DAILY_BUDGET_USD` (`GLOBAL_DAILY_BUDGET_USD`) | Global call & USD daily/monthly budget caps enforced in `site_api_budgets` |

Verify configured providers at any time with:
```bash
python -m search_silo status
python -m search_silo selfcheck --free-only
```

---

## 5. Downstream Read-Only GCS Identity Flow (`search_silo_pages.py`)

Downstream consumers in Waterfall Content OS read Search Silo planned pages via `waterfall-content-os/waterfall-content-os/scripts/search_silo_pages.py` (or `scripts/Start-LocalSEOStack.ps1 -Mode Handoff`):

- **Bucket & Prefix:** Reads `gs://<bucket>/briefs/<project>/` (`content_map.json` and `page-<id>.json`), configured via `SEARCH_SILO_BUCKET` (default `redbuilt-websites-search-silo`).
- **Read-Only Google Cloud Identity Auth:** Uses Python stdlib only with `_NoRedirectHandler` (refuses redirects so Bearer tokens cannot leak to other hosts):
  1. Checks the GCE/Cloud Run metadata server first (`metadata.google.internal/.../default/token`).
  2. Falls back locally to `gcloud auth print-access-token` (`gcloud config get-value account` for diagnostics).
  3. On HTTP `401`/`403` (or missing credentials), raises `BucketAccessDeniedError` naming the active Google Cloud account (`SERVICE ACCOUNT NEEDED: <account>`) rather than falling back to insecure paths.
- **Validation & Safe Execution:** Validates every page against the `HANDOFF.md` contract (`check_handoff_page`), defaults to `--dry-run` (requiring explicit `--go` to generate articles), and tracks processed GCS object `generation` strings atomically in `waterfall-content-os/waterfall-content-os/data/local_state/search_silo_pages_state.json`.
