# Providers

Each section uses the name that `python -m search_silo status` prints. Every provider
returns real data, or a status such as `not_configured` or `error`. None of them invent a value.

Verification notes come from each module's file header. A header that does not describe any
check is marked **No verification record in the file header.** Items under **Not verified** are copied
from those headers. Read them before you rely on the field.

## Summary

| Name | Kind | Environment variables | Module | Called by |
|---|---|---|---|---|
| `google_search_console` | owned_site_data | ADC/service account or popup OAuth (`cloud_credentials`) | `providers/gsc.py` | `import-gsc`, job step `import_gsc` |
| `bing_webmaster` | owned_site_data | `BING_WEBMASTER_API_KEY` or popup OAuth (`MS_CLIENT_ID`/`MS_CLIENT_SECRET`) | `providers/bing.py` | `import-bing`, job step `import_bing` |
| `serper` | serp | `SERPER_API_KEY` | `providers/serp.py` | `serp`, `research` (Google results) |
| `serpapi` | serp | `SERPAPI_KEY` | `providers/serp.py` | `serp`, `research` (Google fallback and Bing, DuckDuckGo, Yahoo, Yandex, Baidu, Naver) |
| `brave` | serp | `BRAVE_SEARCH_API_KEY` | `providers/serp.py` | `serp`, `research` when `brave` is in the engine list |
| `duckduckgo_instant_answer` | entity | none | `providers/serp.py` | no command or job step calls it |
| `google_pagespeed` | page_quality | `GOOGLE_API_KEY` | `providers/google_public.py` | `research --page-speed` |
| `google_crux` | page_quality | `GOOGLE_API_KEY` | `providers/google_public.py` | no command or job step calls it |
| `google_knowledge_graph` | entity | `GOOGLE_API_KEY` | `providers/google_public.py` | no command or job step calls it |
| `open_pagerank` | authority | `OPEN_PAGERANK_API_KEY` | `providers/authority.py` | `research` (when configured) |
| `indexnow` | submission | `INDEXNOW_KEY` | `providers/bing.py` | no command or job step calls it |
| `perplexity_sonar` | ai_answers (CLI only; retired from Studio API) | `PERPLEXITY_API_KEY`, optional `PERPLEXITY_MODEL` | `providers/ai_answers.py` | `ai-citations`, job step `ai_citations` |
| `openai_web_search` | ai_answers (CLI only; retired from Studio API) | `OPENAI_API_KEY`, optional `OPENAI_SEARCH_MODEL` | `providers/ai_openai.py` | `ai-citations`, job step `ai_citations` |
| `gemini_grounded` | ai_answers | `VERTEX_PROJECT` (e.g. `legalai-480809-eb863`), `VERTEX_LOCATION` (default `global`), optional `GEMINI_SEARCH_MODEL` (`gemini-4-carbon` in Studio / `gemini-4-neon` default), or fallback `GEMINI_API_KEY` | `providers/ai_gemini.py` | `ai-citations`, `silo_mapper`, `/silo/chat`, `/silo/generate-page` |
| `fastapi_llm_proxy` | frontier_llm_fleet | `STATELESS_LLM_PROXY_URL`, `STATELESS_LLM_PROXY_API_KEY`, optional `TRUSTED_PROXY_HOSTS` | `fastapi_llm.py` | `/silo/models`, `/silo/chat`, `/silo/generate-page`, `silo_mapper` council |
| `langflow_v1_14_1` | content_workflow | `LANGFLOW_URL`, `DEFAULT_LANGFLOW_FLOW_ID`, optional `LANGFLOW_API_KEY` | `silo_mapper.py` | `/silo/chat`, `/silo/generate-page` (with automatic direct fallback) |
| `langfuse_tracing` | observability | `LANGFUSE_HOST` / `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | `langfuse_tracer.py` | `/silo/map`, `/silo/site/*/content-pack`, `/silo/generate-page`, `/silo/chat` |
| `google_ads_keyword_planner` | keyword_volume | `GOOGLE_ADS_DEVELOPER_TOKEN`, `GOOGLE_ADS_CUSTOMER_ID`, optional `GOOGLE_ADS_LOGIN_CUSTOMER_ID`, `GOOGLE_ADS_API_VERSION` | `providers/keyword_volume.py` | `volumes`, job step `volumes` (preferred over DataForSEO) |
| `dataforseo_keywords` | keyword_volume | `DATAFORSEO_LOGIN`, `DATAFORSEO_PASSWORD` | `providers/keyword_volume.py` | `volumes`, job step `volumes` |
| `dataforseo_backlinks` | authority | `DATAFORSEO_LOGIN`, `DATAFORSEO_PASSWORD` | `providers/backlinks.py` | `backlinks`, job step `backlinks` |
| `serpapi_features` | serp_features | `SERPAPI_KEY` | `providers/serp_features.py` | `serp-features`, job step `serp_features` |

`python -m search_silo status` also reports `engine_coverage`. Only engines with a configured
route show `true`.

---

## google_search_console

- **Kind:** owned_site_data. Returns data only for sites you own.
- **Returns:** search analytics rows (query, page, date), the AI-features slice, sitemaps, sites list, URL inspection.
- **Environment variables:** none. Authentication uses application default credentials (the Cloud Run service account, or `gcloud auth application-default login` locally) or a browser popup OAuth token encrypted in Cloud SQL (`cloud_credentials`, via `/silo/providers/oauth-popup`).
- **Endpoints:** `https://searchconsole.googleapis.com` with `/webmasters/v3/sites`, `/webmasters/v3/sites/{site}/sitemaps`, `/webmasters/v3/sites/{site}/searchAnalytics/query`, and `/v1/urlInspection/index:inspect`.
- **Methods without a caller:** `list_sites`, `list_sitemaps`, `inspect_url`.
- **Verification record:** No verification record in the file header. Not run against a live property.

## bing_webmaster

- **Kind:** owned_site_data.
- **Returns:** query stats, page stats, rank and traffic stats for your own site.
- **Environment variables:** `BING_WEBMASTER_API_KEY`, or a browser popup OAuth token encrypted in Cloud SQL (`cloud_credentials`).
- **Endpoint:** `https://ssl.bing.com/webmaster/api.svc/json/` with `GetUserSites`, `GetQueryStats`, `GetPageStats`, `GetRankAndTrafficStats`, `SubmitUrlBatch`.
- **Methods without a caller:** `rank_and_traffic`, `submit_urls`, `list_sites`.
- **Verification record:** No verification record in the file header. The header states that the AI Performance report has no API.

## serper

- **Kind:** serp. Google organic results.
- **Returns:** organic results, People Also Ask, related searches.
- **Environment variables:** `SERPER_API_KEY`.
- **Endpoint:** `POST https://google.serper.dev/search`.
- **Verification record:** No verification record in the file header. Not run against a live key.

## serpapi

- **Kind:** serp. Results for seven engines.
- **Returns:** organic results, related questions, related searches, for `google`, `bing`, `duckduckgo`, `yahoo`, `yandex`, `baidu`, `naver`.
- **Environment variables:** `SERPAPI_KEY`.
- **Endpoint:** `GET https://serpapi.com/search.json`. The query parameter name changes by engine (`q`, `p`, `text` or `query`).
- **Verification record:** No verification record in the file header. Not run against a live key.

## brave

- **Kind:** serp. Brave's own index.
- **Returns:** web results (title, URL, description).
- **Environment variables:** `BRAVE_SEARCH_API_KEY`.
- **Endpoint:** `GET https://api.search.brave.com/res/v1/web/search`. Count is capped at 20.
- **Verification record:** No verification record in the file header. Not run against a live key.

## duckduckgo_instant_answer

- **Kind:** entity. Keyless.
- **Returns:** heading, abstract, abstract source and URL, answer, definition, and up to 10 related topic texts.
- **Environment variables:** none.
- **Endpoint:** `GET https://api.duckduckgo.com/` with `format=json`.
- **Limit:** the file header says this is not a ranked results API. For DuckDuckGo results use `serpapi` with `engine=duckduckgo`.
- **Callers:** the provider method `answer` has no caller in the CLI, the HTTP API or the job runner.
- **Verification record:** No verification record in the file header. Per the project record, it has been run against the live service.

## google_pagespeed

- **Kind:** page_quality.
- **Returns:** lab performance score (0 to 100), whether field data exists, field percentiles (p75) and categories.
- **Environment variables:** `GOOGLE_API_KEY`.
- **Endpoint:** `GET https://www.googleapis.com/pagespeedonline/v5/runPagespeed`, category `performance`, strategy `mobile` by default.
- **Verification record:** No verification record in the file header. Not run against a live key.

## google_crux

- **Kind:** page_quality. Real-user data.
- **Returns:** p75 values for each Core Web Vitals metric, for one URL or one origin.
- **Environment variables:** `GOOGLE_API_KEY`.
- **Endpoint:** `POST https://chromeuxreport.googleapis.com/v1/records:queryRecord`.
- **Limit:** returns 404 for pages or origins with too little traffic (file notes).
- **Callers:** the `query` method has no caller in the CLI, the HTTP API or the job runner.
- **Verification record:** No verification record in the file header.

## google_knowledge_graph

- **Kind:** entity.
- **Returns:** matching entities (id, name, types, description, score, URL).
- **Environment variables:** `GOOGLE_API_KEY`.
- **Endpoint:** `GET https://kgsearch.googleapis.com/v1/entities:search`.
- **Callers:** the `search` method has no caller in the CLI, the HTTP API or the job runner.
- **Verification record:** No verification record in the file header.

## open_pagerank

- **Kind:** authority. Free third-party score.
- **Returns:** decimal PageRank and global rank per domain. Requests run in batches of 100 domains.
- **Environment variables:** `OPEN_PAGERANK_API_KEY`.
- **Endpoint:** `GET https://openpagerank.com/api/v1.0/getPageRank`.
- **File header:** "Free third-party proxy for link authority" is the module's own description. It says the score is a rough proxy built from Common Crawl link data, not Google's view of a site.
- **Verification record:** No verification record in the file header. Not run against a live key.

## indexnow

- **Kind:** submission.
- **Returns:** the host and the count of URLs submitted.
- **Environment variables:** `INDEXNOW_KEY`.
- **Endpoint:** `POST https://api.indexnow.org/indexnow`. All URLs in one call must share one host. The optional `key_location` is sent only when the method receives one.
- **Notifies:** Bing, Yandex, Naver, Seznam and Yep. Google does not use IndexNow (file header).
- **Callers:** the `submit` method has no caller in the CLI, the HTTP API or the job runner.
- **Verification record:** No verification record in the file header.

## perplexity_sonar

- **Kind:** ai_answers (CLI/job runner only; listed in `_RETIRED_NAMES` in `api.py` and excluded from Studio `/silo/providers` and `/silo/providers/test`).
- **Returns:** the answer text and the URLs Perplexity cited, in order, without duplicates.
- **Environment variables:** `PERPLEXITY_API_KEY`. Optional `PERPLEXITY_MODEL` (default `sonar`).
- **Endpoint:** `POST https://api.perplexity.ai/chat/completions`.
- **Verification record:** No verification record in the file header. Not run against a live key.

## openai_web_search

- **Kind:** ai_answers (CLI/job runner only; listed in `_RETIRED_NAMES` in `api.py` and excluded from Studio `/silo/providers` and `/silo/providers/test`). Used to measure whether a site is cited in ChatGPT-style answers.
- **Returns:** the answer text and every `url_citation` URL in the response.
- **Environment variables:** `OPENAI_API_KEY`. Optional `OPENAI_SEARCH_MODEL` (default `gpt-6.3-astra`).
- **Endpoint:** `POST https://api.openai.com/v1/responses` with the tool `{"type": "web_search"}`.
- **Verification record (from the file header):** VERIFIED against OpenAI's official docs on 2026-12-27. The guide is `https://developers.openai.com/api/docs/guides/tools-web-search`. Endpoint, tool entry and citation fields were checked there. The model name `gpt-6.3-astra` is the one the guide's examples use.
- **Not verified (from the file header):**
  - That the request field "input" accepts a plain string. The examples use it, but the schema was not read.
  - Access to gpt-6.3-astra and web search depends on the account. If it is not available, OpenAI returns an error, which surfaces as ProviderError.
  - The docs page shows no "last updated" date.
  - The file header also notes that the gpt-5-mini model page reports the model as shut down. The provider does not use that model.

## gemini_grounded

- **Kind:** ai_answers. Gemini with Google Search grounding.
- **Returns:** the answer text, the cited URIs, and their titles.
- **Environment variables & Vertex project guard:**
  - **Keyless Vertex AI (preferred):** `VERTEX_PROJECT` (must be `legalai-480809-eb863` when running from `leadenrich-a2b9d`, which rejects Vertex AI calls with HTTP 403) and `VERTEX_LOCATION` (default `global`), using IAM/ADC scope `https://www.googleapis.com/auth/cloud-platform`.
  - **API key fallback:** `GEMINI_API_KEY` is used only when `VERTEX_PROJECT` is unset (and not inferred on Cloud Run when `GEMINI_API_KEY` is absent).
  - **Model:** optional `GEMINI_SEARCH_MODEL` (`gemini-4-carbon` in Studio `/silo/chat`, `/silo/generate-page`, and live deployment; `DEFAULT_MODEL` in `ai_gemini.py` is `gemini-4-neon`).
- **Endpoints:**
  - Vertex global: `POST https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/publishers/google/models/{model}:generateContent`
  - Vertex regional: `POST https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/publishers/google/models/{model}:generateContent`
  - Gemini Developer API fallback: `POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent` with `x-goog-api-key`
  - Both send `"tools": [{"google_search": {}}]`.
- **Notes & blockers:**
  - Redirect URIs (`vertexaisearch.cloud.google.com`) are kept as returned; `silo_mapper` uses the `citation_titles` domain when the redirect host appears.
  - Parsing is defensive: a missing `candidates` list or `groundingMetadata` returns empty citations rather than raising.
  - `leadenrich-a2b9d` rejects direct Vertex AI calls with 403, so cross-project IAM (`VERTEX_PROJECT=legalai-480809-eb863`) is required for `gemini-4-carbon` and other `gemini-4-*` models.

## fastapi_llm_proxy

- **Kind:** frontier_llm_fleet (`search_silo/fastapi_llm.py`). Exposes external frontier text models to Studio (`studio.html`), `/silo/models`, `/silo/chat`, `/silo/generate-page`, and `silo_mapper.multi_model_citation_panel`.
- **Environment variables:** `STATELESS_LLM_PROXY_URL` (required; e.g. `https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1` in `leadenrich-a2b9d`), `STATELESS_LLM_PROXY_API_KEY` (required), and optional `TRUSTED_PROXY_HOSTS`.
- **Endpoints:** `GET {proxy_url}/models` and `POST {proxy_url}/chat/completions` (`max_tokens` is omitted for unthrottled output; `legalai-*`, `2.5`, and media/embedding models are filtered out).
- **Curated Studio selector fleet (`TOP_TIER_MODELS` + `FLASH_TIER_MODELS`):**
  - **Top (10):** `gemini-4-carbon`, `gemini-4-neon`, `gemini-4-argon`, `claude-opus-5-5`, `deepseek-v4-pro`, `glm-5.4`, `glm-5.3`, `kimi-k3.1-pro`, `gpt-6.2-astra`, `qwen4-max`
  - **Flash / Lite (11):** `gemini-4-hydrogen`, `deepseek-v4.1-flash`, `glm-5.3-flash`, `glm-5.3-flashx`, `claude-sonnet-5-5`, `claude-fable-5-2`, `dola-seed-2.0-lite`, `dola-seed-2.0-mini`, `kimi-k3.1-pro-highspeed`, `gpt-6.2-sol`, `qwen3.8-flash`
  - `/silo/models` also appends any additional text frontier models returned by `/v1/models` (cached 5 minutes).
- **Remaining upstream blockers:** live availability and latency of individual third-party models depend on upstream vendor routing/quotas in `stateless-llm-proxy` and have not yet passed a live full-fleet smoke verification here.

## langflow_v1_14_1, silo_mapper & langfuse_tracing

- **Kind:** content_workflow (`search_silo/silo_mapper.py`) and tracing (`search_silo/langfuse_tracer.py`).
- **Environment variables:** `LANGFLOW_URL` (`https://langflow-v2-30591337479.us-central1.run.app` on `leadenrich-a2b9d`), `DEFAULT_LANGFLOW_FLOW_ID` (`e79c95f7-5dba-4b08-b9c6-514447949982` on `leadenrich-a2b9d`), optional `LANGFLOW_API_KEY`; Langfuse uses `LANGFUSE_HOST` (or `LANGFUSE_BASE_URL`), `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`.
- **`silo_mapper`:** builds 2027 SEO/GEO Silo Maps (`build_silo_map`) with pillar/spoke hierarchies, query fan-outs, keyword competitiveness, internal linking graphs, and clean 2027 JSON-LD templates, plus live enrichment gated by `site_api_budgets`.
- **Endpoint:** `POST {LANGFLOW_URL}/api/v1/run/{flow_id}` with `tweaks={"LanguageModelComponent-FLeYF": {"model_name": model}}`.
- **Fallback behavior (`api.py` `/silo/chat`, `/silo/generate-page`):** if `flow_id` is unset or `trigger_langflow` raises an error, requests automatically fall back:
  - Non-`gemini-4-*` models route to `fastapi_llm.chat_completion` (when `STATELESS_LLM_PROXY_API_KEY` and `STATELESS_LLM_PROXY_URL` are configured).
  - `gemini-4-*` models (or when the FastAPI proxy is unconfigured) fall back to keyless Vertex AI `reg.gemini.ask`.
  - Responses include `fallback_reason` when fallback was triggered, and Studio (`studio.html`) surfaces it to the user.
- **Remaining upstream blockers:** upstream third-party SEO/AI providers (`serper`, `serpapi`, `brave`, `bing_webmaster`, `google_search_console`, `google_pagespeed`, `open_pagerank`, `dataforseo_*`, `google_ads_keyword_planner`) still require live key/OAuth verification via `python -m search_silo selfcheck` or `POST /silo/providers/test`.

## google_ads_keyword_planner

- **Kind:** keyword_volume. Google Ads Keyword Planner historical metrics.
- **Returns:** average monthly searches, monthly series, competition, and average CPC in currency units when the API returns it.
- **Environment variables:** `GOOGLE_ADS_DEVELOPER_TOKEN` and `GOOGLE_ADS_CUSTOMER_ID` (required). `GOOGLE_ADS_LOGIN_CUSTOMER_ID` (optional, manager accounts only). `GOOGLE_ADS_API_VERSION` (optional, default `v26`).
- **Endpoint:** `POST https://googleads.googleapis.com/{version}/customers/{customer}:generateKeywordHistoricalMetrics`. The OAuth scope is `https://www.googleapis.com/auth/adwords`, taken from a browser popup OAuth token encrypted in Cloud SQL (`cloud_credentials`, via `/silo/providers/oauth-popup` `google_ads`) or application default credentials.
- **Geo and language:** only countries listed in `GEO_IDS` and languages in `LANGUAGE_IDS` are accepted. Others raise an error rather than guessing an ID.
- **Verification record (from the file header):** checked 2026-12-27 against the official docs.
  - v26 is the newest version in the official docs, released 14 Oct 2026. The v23 sunset is estimated for Feb 2027. VERIFIED.
  - REST path: the v18 REST reference confirms the path. VERIFIED (v18 path).
  - Headers: `Authorization: Bearer`, `developer-token`, and `login-customer-id` only for manager accounts. VERIFIED.
  - Maximum 10,000 keywords and 10 geo targets per request. VERIFIED.
  - Body field names, and the response fields `results[]`, `keywordMetrics`, `avgMonthlySearches`, `monthlySearchVolumes`, `competition`, `averageCpcMicros`. VERIFIED (guide page, snake_case).
  - Language 1000 and geo 2840 appear in the official sample. VERIFIED.
- **Not verified (from the file header):**
  - Language 1001, 1002 and 1003, and geo 2826, 2372, 2036, 2124, 2276, 2250, 2724 are from third-party tables only. UNVERIFIED (official).
  - The v26 REST page could not be read, so the v26 path is not confirmed. The v18 path was confirmed.
  - The `month` field type is not stated in the docs. The code accepts an integer or a month enum name. UNVERIFIED.
  - The `competition` values (LOW, MEDIUM, HIGH) and the UNSPECIFIED and UNKNOWN values were not listed on the pages read. UNVERIFIED.
  - Bids and average CPC are in micros of the account currency. DataForSEO CPC is in USD. The header says the two are not interchangeable.
  - Close variants are merged. Some requested keywords come back only as close variants and are absent from `results`. They are omitted, not guessed.
- **Test accounts:** the header notes test accounts have no real volume data.

## dataforseo_keywords

- **Kind:** keyword_volume. DataForSEO Google Ads search volume, live endpoint. Paid per request.
- **Returns:** average monthly searches, competition, CPC in USD, monthly series.
- **Environment variables:** `DATAFORSEO_LOGIN` and `DATAFORSEO_PASSWORD`. Used as HTTP Basic credentials.
- **Endpoint:** `POST https://api.dataforseo.com/v3/keywords_data/google_ads/search_volume/live`.
- **Limits:** up to 1000 keywords per task, and at most 12 live requests per minute per account (file notes).
- **Verification record (from the file header):** checked 2026-12-27 against the official DataForSEO docs.
  - Endpoint, HTTP Basic auth, request body shape, the 1000-keyword maximum, and the 12-requests-per-minute live limit. VERIFIED.
  - Response: `status_code` (20000 means success), and `tasks[].result[]` with `keyword`, `competition`, `search_volume`, `cpc` (USD) and `monthly_searches[]`. VERIFIED.
  - `location_code` 2840 (United States) and `language_code` "en" appear in the official example. VERIFIED.
- **Not verified (from the file header):**
  - location_code 2826 (UK) and the other country codes come from a third-party table, not the official DataForSEO page. UNVERIFIED (official).
  - Language codes "de", "fr" and "es". The official languages page could not be read. UNVERIFIED.
  - Each keyword is limited to 80 characters and 10 words. The code does not enforce this.

## dataforseo_backlinks

- **Kind:** authority. Real backlink data for any domain. Paid per request.
- **Returns:** backlink count, referring domains, referring main domains, rank, spam score, broken backlinks, first seen. Also referring domain lists.
- **Environment variables:** `DATAFORSEO_LOGIN` and `DATAFORSEO_PASSWORD`.
- **Endpoints:** `POST https://api.dataforseo.com/v3/backlinks/summary/live` and `POST https://api.dataforseo.com/v3/backlinks/referring_domains/live`.
- **Verification record (from the file header):** checked 2026-12-27 against the official DataForSEO docs, via WebFetch. The header says the fetch tool returns a summary, so field names should be re-checked against a live response.
  - Both endpoints, HTTP Basic auth, the JSON-array task body and the `target` parameter. VERIFIED.
  - `limit` for referring domains (default 100, max 1000). VERIFIED.
  - Summary fields: `target`, `first_seen`, `rank`, `backlinks`, `backlinks_spam_score`, `referring_domains`, `referring_main_domains`, `broken_backlinks`. VERIFIED.
  - Referring-domain items: `domain`, `rank`, `backlinks`, `first_seen`. VERIFIED.
- **Not verified (from the file header):**
  - The full status_code table. The meaning of 20000 against other codes (40xxx, 50xxx) was not fetched. The code treats any value other than 20000 as an error.
  - The rank scale. The summary page gives one_thousand as the default. No rank_scale is sent, so ranks are on the API default scale.
  - No live API call was made, so the response shapes are documented, not tested live.

## serpapi_features

- **Kind:** serp_features. Google result-page features for one query.
- **Returns:** AI Overview presence and cited domains, featured snippet (answer box), People Also Ask questions, local pack businesses, knowledge graph, top stories, videos, shopping, and the own domain's organic position.
- **Environment variables:** `SERPAPI_KEY`.
- **Endpoints:** `GET https://serpapi.com/search.json` with `engine=google`. If the AI Overview needs a second request, `engine=google_ai_overview` with `page_token`.
- **Verification record (from the file header):** checked 2026-12-27 against serpapi.com. Quotes were paraphrased and keys are exact.
  - AI Overview keys `ai_overview`, `text_blocks`, `references` and `page_token`, with reference fields `title`, `link`, `snippet`, `source` and `index`. The cited URL is in `link`. VERIFIED on the AI Overview pages.
  - The token-only case and the second request with engine `google_ai_overview`. The blog post of 2025-09-12 confirms the engine and parameter. VERIFIED.
  - Featured snippet key `answer_box`, People Also Ask key `related_questions` (item field `question`), and `knowledge_graph`, `shopping_results`, `top_stories`, `inline_videos`. VERIFIED on the linked pages.
- **Not verified (from the file header):**
  - The top-level JSON shape of the `google_ai_overview` engine response. The code assumes an `ai_overview` object with `text_blocks` and `references`. Anything else yields no citations. UNVERIFIED.
  - Whether an overview can appear with `text_blocks` but without `page_token` on the first call. Both shapes are handled. UNVERIFIED.
  - A bare list under `local_results`. The docs do not show one. It is handled defensively. UNVERIFIED.
  - How often Google shows an AI Overview for a query, country or language. Not verified. A missing `ai_overview` key is reported as "not present in this response", nothing more.
  - The header records that the fetch of the search-api page was cut off before its `answer_box` and `ai_overview` sections. Those keys were confirmed from the sub-pages instead.
- **Failed AI Overview:** a block that holds only an `error` ("Can't generate an AI overview right now") is treated as not present.

---

## Local modules (no provider, no key)

These modules fetch public pages or read local files. They need no environment variables.

- **Page audit** (`search_silo/page_audit.py`, command `audit`). Fetches one public page, respects robots.txt, identifies itself with a user agent string, and reports word count, headings, links, images, schema types, author, dates and canonical. Status values include `ok`, `blocked_by_robots`, `blocked_unsafe_url`, `fetch_error` and `http_error`. The file header says nothing is guessed: a page that cannot be fetched is recorded with its status. Run against live sites per the project record.
- **AI crawler access** (`search_silo/ai_visibility.py`, command `ai-access`). Reads `robots.txt` and reports which search, user and training crawlers are allowed. Run against live sites per the project record.
- **AI readiness** (`search_silo/ai_visibility.py`, command `ai-ready`). Runs 11 page checks (content in raw HTML, indexable, snippets allowed, structured data, no deprecated schema, entity identity anchored, author, dates, canonical host, descriptive headings, and RAG passage extractability). Run against live sites per the project record.
- **Server log analysis** (`search_silo/log_analysis.py`, command `logs`). Reads a plain-text or `.gz` access log, in combined or common format or JSON lines, and counts crawler visits. User agents can be spoofed. The module states this.
