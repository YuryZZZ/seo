# TASK-095: Robots Exclusion Protocol (REP), X-Robots-Tag & Indexing Directive Conflict Resolution Engine

**Status**: COMPLETED  
**Component**: `src/api/rep_engine.py`, `src/api/schemas.py`, `src/api/routes/rep.py`, `tests/test_api_rep.py`  
**Started**: 2026-09-06T20:54:30+01:00  
**Completed**: 2026-09-06T21:05:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `ac0577c5-ed8e-46e3-a9de-8a41cbe2ddc5/task-10`)  
**Related**: TASK-085 (XML Sitemaps & robots.txt), TASK-091 (Crawler Logs), TASK-094 (Redirects & Canonicals)  

---

## 1. Goal & Requirements
1. **Robots Exclusion Protocol (REP) & Indexing Directive Engine (`src/api/rep_engine.py`)**:
   - Parse all standard and extended robots directives across multiple concurrent sources:
     * Standard: `index`, `noindex`, `follow`, `nofollow`, `none`, `all`
     * Advanced: `noarchive`, `nosnippet`, `noimageindex`, `notranslate`, `unavailable_after`
     * Google Extended / Discover: `max-snippet:[N]`, `max-image-preview:[none|standard|large]`, `max-video-preview:[N]`
   - Multi-Source Reconciliation & Conflict Detection:
     * **Disallowed in robots.txt while having Noindex (`disallowed_and_noindex`)**: Critical SEO trap where Googlebot is blocked from crawling the page to read the `noindex` directive, resulting in the URL remaining indexed without a snippet.
     * **Sitemap Inclusion with Noindex (`sitemap_with_noindex`)**: Inconsistent signal where URL is declared in XML sitemap but flagged with `noindex`.
     * **Header vs HTML Meta Conflict (`header_html_conflict`)**: Contradiction between HTTP `X-Robots-Tag` and HTML `<meta name="robots">` (HTTP headers take precedence in search engines).
     * **User-Agent Specific Override (`user_agent_conflict`)**: Generic `robots` tag conflicts with bot-specific tag (`googlebot`, `bingbot`).
     * **Internal Contradiction (`contradictory_directives`)**: Directives such as `index, noindex` simultaneously present in the same tag.
     * **Google Discover Ineligibility (`discover_ineligible`)**: Missing `max-image-preview:large` on editorial/article content, capping traffic from Google Discover.
     * **Snippet Suppression (`snippet_suppression`)**: `nosnippet` or `max-snippet:0` actively degrading organic search CTR.
   - Comprehensive Health Score & Verdicts:
     * `is_indexable: bool`
     * `is_followable: bool`
     * `is_discover_eligible: bool`
     * `is_snippet_allowed: bool`
     * `rep_health_score: float` (0-100)
   - Code & Directives Generator:
     * Standardized HTML `<meta name="robots">` tag
     * Nginx `add_header X-Robots-Tag` directive
     * Apache `Header set X-Robots-Tag` directive
     * Next.js metadata object (`robots` key in `metadata`)

2. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `RepConflictType` enum
   - `RobotsDirectiveSet` model
   - `RepAuditRequest` and `RepAuditResult` models
   - `RepBatchAuditRequest` and `RepBatchAuditResponse` models
   - `RepRuleGenerateRequest` and `RepRuleGenerateResponse` models
   - `RepStandardsCatalogResponse` model

3. **FastAPI Endpoints (`src/api/routes/rep.py`)**:
   - `POST /api/v1/rep/audit`: Single page audit across headers, HTML, robots.txt, and sitemap.
   - `POST /api/v1/rep/audit-batch`: Bulk batch audit with aggregated health metrics and systemic recommendations.
   - `POST /api/v1/rep/generate`: Code snippet generator for HTML, Nginx, Apache, and Next.js.
   - `GET /api/v1/rep/standards`: Authoritative guide on REP standards, precedence rules, and anti-patterns.

4. **Verification Gates**:
   - >60% statement coverage on changed code. (Achieved **92% statement coverage**: 252/277 statements in `rep_engine.py`, 45/45 statements in `rep.py`, 297/322 total).
   - 100% pass rate in `tests/test_api_rep.py` (32/32 passed in 70.20s).
   - Zero regressions across full API multi-suite (504/504 passed across 31 suites in 71.90s).
   - Zero regressions across core pipeline regression (33/33 passed in 271.29s).
   - Combined verification: 537/537 passed with 0 failures.

---

## 2. Verification Evidence
```
Name                    Stmts   Miss  Cover   Missing
-----------------------------------------------------
src\api\rep_engine.py     277     25    91%
src\api\routes\rep.py      45      0   100%
-----------------------------------------------------
TOTAL                     322     25    92%

======================= 32 passed, 1 warning in 70.20s ========================
```
Full 31 API multi-suite regression:
```
================= 504 passed, 5 warnings in 71.90s (0:01:11) ==================
```
Core pipeline regression:
```
================= 33 passed, 5 warnings in 271.29s (0:04:31) ==================
```

