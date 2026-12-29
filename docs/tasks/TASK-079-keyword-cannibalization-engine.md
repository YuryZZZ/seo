# TASK-079: Keyword Cannibalization & Content Overlap Prevention Engine

**Status**: DONE  
**Component**: `src/api/cannibalization_engine.py`, `src/api/schemas.py`, `src/api/routes/cannibalization.py`, `tests/test_api_cannibalization.py`  
**Started**: 2026-09-06T19:47:00+01:00  
**Completed**: 2026-09-06T19:55:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `7c8a40b3-f9fe-4c6f-ad88-64e16c599024/task-26`)  
**Related**: TASK-078 (Content Audit Engine), TASK-077 (Job Result Export), TASK-076 (Batch Job Ingestion)  

---

## 1. Goal & Requirements
1. **Keyword Cannibalization & Content Overlap Engine (`src/api/cannibalization_engine.py`)**:
   - Pure Python standard library implementation (zero external heavy dependencies).
   - Prevents search engines from splitting page rank and demoting duplicate or competing pages.
   - Core analytics and detection logic:
     1. **Search Intent Classification**:
        - `informational` (how, what, why, when, guide, tutorial, explanation, tips).
        - `commercial` (best, top, review, vs, comparison, alternative).
        - `transactional` (buy, order, price, pricing, cost, quote, hire, cheap, discount).
        - `navigational` (login, portal, official, brand portal).
     2. **Similarity Metrics**:
        - Token-based Jaccard similarity and n-gram overlap on focus keywords and secondary keywords.
        - Title tag semantic and lexical overlap.
        - Heading structure (H1/H2) overlap and topical coverage intersection.
        - URL slug collision risk.
     3. **Multi-Factor Risk Scoring (0.0 to 100.0)**:
        - Weighted composite score: Keyword overlap (40%), Title overlap (25%), Heading overlap (20%), Intent alignment (15%).
        - Risk level: `critical` (>=80), `high` (>=65), `medium` (>=40), `low` (<40).
     4. **Actionable Remediation Directives**:
        - `merge_content`: Critical/high conflict with identical intent → consolidate into single authoritative canonical page or 301 redirect.
        - `differentiate_intent`: Moderate conflict with same topic but potential divergent intent → reposition candidate to distinct sub-intent or add long-tail qualifier.
        - `retarget_keyword`: Keyword conflict without structural overlap → select an alternative primary focus keyword.
        - `proceed`: Low overlap (<40 score) → safe to publish with no ranking collision.
     5. **Corpus & Cluster Auditing**:
        - Cross-comparison of site-wide corpus or batch of pages to group pages into cannibalization clusters with connected-component graph analysis.

2. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `SearchIntent`: Enum (`informational`, `commercial`, `transactional`, `navigational`).
   - `CannibalizationRisk`: Enum (`low`, `medium`, `high`, `critical`).
   - `CannibalizationAction`: Enum (`proceed`, `retarget_keyword`, `differentiate_intent`, `merge_content`).
   - `CorpusPageItem`: Model with `id`, `url`, `title`, `focus_keyword`, `secondary_keywords`, `headings`, `search_intent`.
   - `CannibalizationConflict`: Model with `target_id`, `target_url`, `target_title`, `target_keyword`, `risk_score`, `risk_level`, `candidate_intent`, `target_intent`, `keyword_overlap`, `title_overlap`, `heading_overlap`, `action`, `reasoning`.
   - `CandidateCheckRequest` & `CandidateCheckResponse`.
   - `CorpusAuditRequest` & `CorpusAuditResponse`.

3. **REST Endpoints (`src/api/routes/cannibalization.py`)**:
   - `POST /api/v1/cannibalization/check`: Check candidate against an existing page corpus.
   - `POST /api/v1/cannibalization/audit-corpus`: Audit entire corpus for multi-page cannibalization clusters.
   - `POST /api/v1/cannibalization/classify-intent`: Classify search intent for a query or title.

4. **Verification Gates**:
   - Statement coverage >60% on `src/api/cannibalization_engine.py` and `src/api/routes/cannibalization.py`.
   - Comprehensive unit and integration test suite in `tests/test_api_cannibalization.py`.
   - Negative and error-handling test cases.
   - Zero regressions across the full regression test pack.

---

## 5. Verification & Test Evidence
- **Suite**: `tests/test_api_cannibalization.py`
- **Result**: **26/26 PASSED** in 76.85s.
- **Statement Coverage**:
  | File | Statements | Missed | Coverage | Gate (>60%) |
  |------|------------|--------|----------|-------------|
  | `src/api/cannibalization_engine.py` | 247 | 15 | **94%** | PASSED |
  | `src/api/routes/cannibalization.py` | 28 | 6 | **79%** | PASSED |
  | **Combined** | **275** | **21** | **92%** | **PASSED** |

- **Full 17-Suite Regression Verification**:
  - `tests/test_api_health.py`
  - `tests/test_api_jobs.py`
  - `tests/test_api_agents.py`
  - `tests/test_api_pseo.py`
  - `tests/test_api_automation.py`
  - `tests/test_master_registry.py`
  - `tests/test_cli.py`
  - `tests/test_automation_cache.py`
  - `tests/test_job_store.py`
  - `tests/test_worker_pool.py`
  - `tests/test_worker_pool_resilience.py`
  - `tests/test_job_progress_and_webhooks.py`
  - `tests/test_webhook_dlq_and_sse_streaming.py`
  - `tests/test_api_batch_and_priority_queue.py`
  - `tests/test_api_job_export.py`
  - `tests/test_api_audit_engine.py`
  - `tests/test_api_cannibalization.py`
  - **Result**: **237/237 PASSED with zero failures** in 74.95s.

