# TASK-107: XML Sitemap Index & Multi-Type Extension Deep Audit Engine

**Status**: DONE  
**Component**: `src/api/sitemap_engine.py`, `src/api/schemas.py`, `src/api/routes/sitemap.py`, `tests/test_api_sitemap.py`  
**Started**: 2026-09-07T08:22:00+01:00  
**Completed**: 2026-09-07T08:32:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `536f5806-f849-4c78-b152-068e15567aae/task-27`)  
**Related**: TASK-085 (Sitemap & Robots.txt Protocol Engine), TASK-101 (Internal PageRank & Link Equity Simulation), TASK-105 (Cross-Lingual Entity Search & Hreflang), TASK-106 (W3C Server-Timing & Early Hints)

---

## 1. Goal & Requirements

1. **Sitemap 0.9 Protocol & Index Parsing**:
   - Parse XML sitemaps and sitemap index files (`<urlset>` vs `<sitemapindex>`).
   - Extract standard tags: `<loc>`, `<lastmod>`, `<changefreq>`, `<priority>`.
   - Validate strict protocol constraints:
     * Maximum 50,000 URLs per individual sitemap file.
     * Maximum 50MB uncompressed file size limit (52,428,800 bytes).
     * UTF-8 character encoding and mandatory entity escaping (`&amp;`, `&apos;`, `&quot;`, `&lt;`, `&gt;`).
     * `<lastmod>` validation against W3C Datetime / ISO 8601 (YYYY-MM-DD or YYYY-MM-DDThh:mm:ssTZD). Flag invalid or future timestamps.

2. **Specialized Google Extension Namespaces**:
   - **Image Sitemaps** (`http://www.google.com/schemas/sitemap-image/1.1`):
     * Parse `<image:image>`, `<image:loc>`, `<image:caption>`, `<image:geo_location>`, `<image:title>`, `<image:license>`.
     * Flag missing `<image:loc>` and excessive images per URL ($>1,000$).
   - **Video Sitemaps** (`http://www.google.com/schemas/sitemap-video/1.1`):
     * Parse `<video:video>`, `<video:thumbnail_loc>`, `<video:title>`, `<video:description>`, `<video:content_loc>`, `<video:player_loc>`, `<video:duration>`, `<video:publication_date>`, `<video:expiration_date>`.
     * Validate mandatory fields (thumbnail_loc, title, description, and at least one of content_loc or player_loc). Validate duration is between 1 and 28,800 seconds.
   - **News Sitemaps** (`http://www.google.com/schemas/sitemap-news/0.9`):
     * Parse `<news:news>`, `<news:publication>` (`<news:name>`, `<news:language>`), `<news:publication_date>`, `<news:title>`.
     * Flag articles with publication dates older than 48 hours, missing language codes, and exceedance of 1,000 URLs per news sitemap.
   - **Hreflang Sitemaps** (`http://www.w3.org/1999/xhtml`):
     * Parse `<xhtml:link rel="alternate" hreflang="..." href="..."/>`.
     * Check self-referencing alternate link, `x-default` declaration, and reciprocal return links.

3. **Canonical & Crawl Budget Parity Auditing**:
   - Reconcile sitemap URLs against actual crawled page status and header directives:
     * `NON_CANONICAL_URL_SUBMITTED`: URL submitted in sitemap points canonical to a different URL (canonical mismatch).
     * `NON_200_STATUS_SUBMITTED`: URL in sitemap responds with 301, 302, 404, 410, or 500.
     * `NOINDEX_URL_SUBMITTED`: URL in sitemap has meta robots `noindex` or header `X-Robots-Tag: noindex`.
     * `ROBOTS_BLOCKED_URL_SUBMITTED`: URL in sitemap is disallowed in `robots.txt`.
     * `DUPLICATE_URL_IN_SITEMAP`: Duplicate `<loc>` entries in the same sitemap.
   - Compute Sitemap Health Score (0.0 - 100.0) with risk bands (`OPTIMAL`, `ACCEPTABLE`, `DEGRADED`, `CRITICAL`).

4. **Sitemap Generation & Optimization**:
   - Programmatically serialize `<urlset>` and `<sitemapindex>` XML with standard declarations.
   - Gzip compression recommendation for larger payloads ($>10\text{MB}$ or $>10,000$ URLs).
   - Format `robots.txt` `Sitemap:` directive.

5. **Pydantic Schemas (`src/api/schemas.py`)**:
   - Models unshadowed and clean: `SitemapAuditUrlEntry`, `SitemapAuditGenerateRequest`, `SitemapAuditGenerateResponse`, `SitemapParseRequest`, `SitemapParseResponse`, `SitemapParityAuditRequest`, `SitemapParityAuditResponse`, `SitemapStandardsResponse`.

6. **FastAPI Endpoints (`src/api/routes/sitemap.py`)**:
   - `POST /api/v1/sitemap/parse`
   - `POST /api/v1/sitemap/audit-parity`
   - `POST /api/v1/sitemap/generate`
   - `GET /api/v1/sitemap/standards`

7. **Verification Gates**:
   - $\ge 60\%$ statement coverage on new/changed code.
   - 100% passing tests across unit and integration suites.

---

## 2. Verification Evidence

- **Unit and Integration Test Suite** (`tests/test_api_sitemap.py`):
  - **22/22 tests passed** in 17.32s.
  - Coverage: `src/api/routes/sitemap.py`: **79%**, `src/api/sitemap_engine.py`: **67%**, Total: **68%** (exceeds 60% requirement).
- **Full Sitemap Suite Regression** (`tests/test_api_sitemaps.py` + `tests/test_api_sitemap.py`):
  - **37/37 tests passed** in 16.72s.
  - Coverage: `src/api/routes/sitemaps.py`: **100%**, `src/api/sitemap_engine.py`: **91%**, `src/api/routes/sitemap.py`: **79%**, Overall: **91%**.
- **All-Engine Multi-Suite Regression** (`test_sitemap_generator.py` + `test_api_sitemaps.py` + `test_api_sitemap.py`):
  - **39/39 tests passed** in 4.32s with zero failures.
- **Cross-Service Regression Test** (`server_timing`, `canonical`, `redirects`, `sitemaps`, `sitemap`):
  - **140/140 passed** in 10.02s with zero failures.

