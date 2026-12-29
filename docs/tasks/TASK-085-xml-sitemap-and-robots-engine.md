# TASK-085: XML Sitemap, Index Partitioning & Robots.txt Crawler Directive Engine

**Status**: DONE  
**Component**: `src/api/sitemap_engine.py`, `src/api/schemas.py`, `src/api/routes/sitemaps.py`, `tests/test_api_sitemaps.py`  
**Started**: 2026-09-06T20:12:00+01:00  
**Completed**: 2026-09-06T20:17:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `7c8a40b3-f9fe-4c6f-ad88-64e16c599024/task-26`)  
**Related**: TASK-084 (Content Outline), TASK-083 (Schema.org & GEO Knowledge Graph), TASK-082 (Internal Linking), TASK-078 (Content Audit)  

## Verification Evidence:
- **Test Suite**: `tests/test_api_sitemaps.py` (15/15 passing in 14.57s; 312/312 passing across all 22 test suites in 20.22s with 0 failures)
- **Coverage**: 100% on `src/api/routes/sitemaps.py` (25 stmts), 95% on `src/api/sitemap_engine.py` (204 stmts) -> 96% combined coverage (far exceeding the 60% requirement).
- **Features Verified**: Standard Sitemaps 0.9 urlset generator, Google Image & Google News extensions, automatic sitemap index partitioning with custom limits, RFC 9309 robots.txt formatting, Google robots.txt pattern matching (`*`, `$`, longest-match precedence, and allow-over-disallow tiebreakers), and full REST error handling.

---

## 1. Goal & Requirements
1. **XML Sitemap & Partitioning Engine (`src/api/sitemap_engine.py`)**:
   - Pure Python standard library implementation (`xml.etree.ElementTree`, `datetime`, `re`, `urllib.parse`).
   - Standard Sitemaps 0.9 protocol compliance (`http://www.sitemaps.org/schemas/sitemap/0.9`).
   - Features:
     1. **Standard URL Set Generation**:
        - Encodes `<loc>`, `<lastmod>` (ISO 8601 YYYY-MM-DD or full timestamp), `<changefreq>`, and `<priority>`.
        - Validates priority range [0.0, 1.0] and valid changefreq values.
     2. **Google Media Extensions**:
        - Image sitemaps (`xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"`): `<image:loc>`, `<image:title>`, `<image:caption>`.
        - News sitemaps (`xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"`): `<news:publication>`, `<news:name>`, `<news:language>`, `<news:publication_date>`, `<news:title>`.
     3. **Sitemap Index Partitioning**:
        - Automatically partitions URLs when count exceeds threshold (configurable, default 50,000, testable at custom sizes like 500 or 1,000).
        - Generates valid `<sitemapindex>` linking child sitemaps (`sitemap-1.xml`, `sitemap-2.xml`, etc.).
     4. **Robots.txt Engine & Path Matcher**:
        - Formats RFC 9309 / Google specification compliant `robots.txt`.
        - User-agent groups (`*`, `Googlebot`, `GPTBot`, `ClaudeBot`, `PerplexityBot`, etc.).
        - `Allow:`, `Disallow:`, `Crawl-delay:`, `Sitemap:`, `Host:` directives.
        - Deterministic Path Testing algorithm implementing Google robots.txt pattern matching (`*` wildcard and `$` end-of-URL anchor) to verify crawler access rules.

2. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `SitemapChangeFreq`: Enum (`always`, `hourly`, `daily`, `weekly`, `monthly`, `yearly`, `never`).
   - `SitemapImageItem`: Model (`loc`, `title`, `caption`).
   - `SitemapNewsPublication`: Model (`name`, `language`).
   - `SitemapNewsItem`: Model (`publication`, `publication_date`, `title`).
   - `SitemapUrlEntry`: Model (`loc`, `lastmod`, `changefreq`, `priority`, `images`, `news`).
   - `SitemapGenerateRequest`: Model (`entries`, `base_sitemap_url`, `partition_limit`).
   - `SitemapPartitionOutput`: Model (`filename`, `url_count`, `xml_content`).
   - `SitemapGenerateResponse`: Model (`is_partitioned`, `total_urls`, `partition_count`, `index_xml`, `partitions`, `generated_at`).
   - `RobotsRuleDirective`: Model (`user_agent`, `allow`, `disallow`, `crawl_delay`).
   - `RobotsTxtGenerateRequest`: Model (`rules`, `sitemaps`, `host`).
   - `RobotsTxtGenerateResponse`: Model (`content`, `rule_count`, `sitemap_count`, `generated_at`).
   - `RobotsPathTestRequest`: Model (`robots_txt`, `user_agent`, `path`).
   - `RobotsPathTestResponse`: Model (`path`, `user_agent`, `is_allowed`, `matched_rule`, `reason`).

3. **REST Endpoints (`src/api/routes/sitemaps.py`)**:
   - `POST /api/v1/sitemaps/generate`: Generate XML sitemap or sitemap index with child partitions.
   - `POST /api/v1/robots/generate`: Generate standards-compliant robots.txt.
   - `POST /api/v1/robots/test`: Test crawler access for a path against robots.txt directives.

4. **Verification Gates**:
   - Statement coverage >60% on `src/api/sitemap_engine.py` and `src/api/routes/sitemaps.py`.
   - Unit & integration tests in `tests/test_api_sitemaps.py`.
   - Negative and error-handling tests.
   - Zero regressions across the full regression test pack (248+ tests).
