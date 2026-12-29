# TASK-096: Faceted Navigation, Query Parameter Canonicalization & Crawl Budget Engine

**Status**: COMPLETED  
**Component**: `src/api/canonical_engine.py`, `src/api/schemas.py`, `src/api/routes/canonical.py`, `tests/test_api_canonical.py`  
**Started**: 2026-09-06T21:05:00+01:00  
**Completed**: 2026-09-06T21:09:40+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `7c8a40b3-f9fe-4c6f-ad88-64e16c599024/task-26`)  
**Related**: TASK-085 (Sitemaps & Robots), TASK-090 (Hreflang), TASK-094 (Redirects & Canonicals), TASK-095 (Robots Exclusion)  

---

## 1. Goal & Requirements
1. **Canonical & Faceted Navigation Engine (`src/api/canonical_engine.py`)**:
   - Multi-category Query Parameter Classifier:
     * **Tracking & Analytics**: `utm_*`, `gclid`, `gclsrc`, `dclid`, `fbclid`, `msclkid`, `zanpid`, `mc_eid`, `_hsenc`, `_hsmi`, `ref`, `source`, `affiliate_id`, `spm`, `igshid`, `yclid`. (Action: STRIP).
     * **Session Identifiers**: `session_id`, `sid`, `phpsessid`, `jsessionid`, `aspsessionid`. (Action: STRIP / CANONICALIZE TO BASE).
     * **Sorting & Ordering**: `sort`, `order`, `orderby`, `dir`, `sort_by`. (Action: CANONICALIZE TO BASE, NOINDEX).
     * **Pagination**: `page`, `p`, `offset`. (Action: PRESERVE & SELF-CANONICALIZE for $N > 1$, PRUNE for $N = 1$).
     * **Faceted Navigation Filters**: `color`, `size`, `brand`, `category`, `price_min`, etc.
       - Single indexable facet (e.g. brand or category) allowed up to `max_indexable_facets` (default: 1).
       - Combinatorial multi-facets ($N > \text{max}$) $\rightarrow$ marked `noindex, follow`, canonicalizing back to primary facet or base URL.
   - Deterministic Canonical URL Synthesizer:
     * Scheme and netloc lowercasing, default port removal (:80, :443).
     * URL fragment removal (`#section`).
     * Redundant default values removal (`page=1`, `sort=default`, `sort=relevance`).
     * Alphabetical query parameter sorting (`?a=1&b=2` vs `?b=2&a=1`).
     * Self-referential rel="canonical" HTML tag output.
   - Crawl Budget & Combinatorial Explosion Cluster Auditor:
     * Ingests batch URL list (crawl logs or sitemap).
     * Maps URL variants to their canonical targets.
     * Computes `crawl_budget_waste_ratio` = $(\text{total} - \text{unique}) / \text{total}$.
     * Assigns crawl risk level (`low`, `moderate`, `high`, `critical`).
     * Generates `robots.txt` Disallow patterns targeting high-waste parameter traps.

2. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `ParamCategory` enum
   - `ParamAction` enum
   - `ParamClassification`
   - `UrlCanonicalizeRequest`
   - `UrlCanonicalizeResponse`
   - `FacetedClusterAnalysisRequest`
   - `DuplicateCanonicalGroup`
   - `FacetedClusterAnalysisResponse`
   - `CanonicalPolicyCatalogResponse`

3. **FastAPI Endpoints (`src/api/routes/canonical.py`)**:
   - `POST /api/v1/canonical/canonicalize`: Normalizes a single URL, strips tracking params, enforces facet policies, and generates canonical HTML tag.
   - `POST /api/v1/canonical/audit-cluster`: Audits a batch cluster of URLs for crawl budget waste, duplicate variants, and generates robots.txt disallow directives.
   - `GET /api/v1/canonical/policies`: Returns catalog of parameter categories, default rules, and SEO best practices.

4. **Verification Gates**:
   - >60% statement coverage on changed code. (Achieved **100% statement coverage**: 215/215 statements in `canonical_engine.py`, 34/34 statements in `canonical.py`, 249/249 total).
   - 100% pass rate in `tests/test_api_canonical.py` (31/31 passed in 40.13s).
   - Zero regressions across multi-suite test suite (290/290 passed across 12 API suites in 28.84s).

---

## 2. Verification Evidence
```
---------- coverage: platform win32, python 3.12.10-final-0 ----------
Name                          Stmts   Miss  Cover   Missing
-----------------------------------------------------------
src\api\canonical_engine.py     215      0   100%
src\api\routes\canonical.py      34      0   100%
-----------------------------------------------------------
TOTAL                           249      0   100%

======================= 31 passed, 1 warning in 40.13s ========================
```
Multi-suite regression:
```
tests\test_api_canonical.py ...............................              [ 10%]
tests\test_api_rep.py ................................                   [ 21%]
tests\test_api_redirects.py ...................................          [ 33%]
tests\test_api_backlinks.py ..........................                   [ 42%]
tests\test_api_serp_volatility.py ................                       [ 48%]
tests\test_api_crawler_logs.py ................................          [ 59%]
tests\test_api_hreflang.py .................................             [ 70%]
tests\test_api_indexnow.py ..................                            [ 77%]
tests\test_api_cwv.py .................                                  [ 83%]
tests\test_api_geo.py ..............                                     [ 88%]
tests\test_api_eeat.py ................                                  [ 94%]
tests\test_api_sitemaps.py ................                              [100%]
======================= 290 passed, 1 warning in 28.84s =======================
```
