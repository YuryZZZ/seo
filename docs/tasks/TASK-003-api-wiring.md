# TASK-003: Wire Google API Clients (GSC + Custom Search)

**Status:** DONE  
**Phase:** DEVELOP & VALIDATE  
**Date:** 2026-03-27  
**Updated:** 2026-09-03T19:07:00Z  
**Components:** `src/apis/google_search_console.py`, `src/apis/google_custom_search.py`, `src/analytics_iteration.py`, `src/keyword_researcher.py`, `src/competitor_analyzer.py`, `src/backlink_analyzer.py`

---

## Objective
Verify, wire, and validate Google Search Console (GSC) and Google Custom Search API clients across framework modules and service registry contracts.

## Implementation Details
1. **GSC Client**:
   - `src/apis/google_search_console.py` provides `GoogleSearchConsoleAPI` extending service contract `google_search_console`.
   - Supports Bearer OAuth tokens (`ya29...`), Authorization headers, and API keys.
   - Wired into `src/analytics_iteration.py` via `fetch_real_gsc_analytics()` and `setup_gsc_mapping()`.
2. **Google Custom Search Client**:
   - `src/apis/google_custom_search.py` provides `GoogleCustomSearchAPI` extending service contract `google_custom_search`.
   - Wired into:
     - `src/keyword_researcher.py` (live SERP queries & keyword extraction)
     - `src/competitor_analyzer.py` (competitor URL harvesting & gap discovery)
     - `src/backlink_analyzer.py` (indexed backlink discovery)
     - `src/serp_analyzer.py` (SERP ranking analysis)
3. **Service Registry**:
   - Contracts defined in `src/apis/service_registry.py` with budget tracking, retry policies, and timeouts.

## Verification Evidence
- `tests/test_api_integrations_clients.py`:
  - `test_google_custom_search_query` [PASS]
  - `test_gsc_search_analytics` [PASS]
  - `test_youtube_video_details` [PASS]
  - `test_brave_search_query` [PASS]
  - `test_tavily_search_query` [PASS]
  - `test_perplexity_search_query` [PASS]
  - `test_glm_search_query` [PASS]
- `tests/test_analytics.py`:
  - 5/5 tests passed including `test_gsc_api_placeholder`, `test_seo_dashboard`, `test_keyword_tracker`, `test_anomaly_detector`, `test_report_exporter`.
- Full suite of 12 tests passed in 2.79s.
