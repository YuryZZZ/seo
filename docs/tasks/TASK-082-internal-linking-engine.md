# TASK-082: Internal Linking & Topical Authority Graph Recommendation Engine

**Status**: DONE  
**Component**: `src/api/internal_link_engine.py`, `src/api/schemas.py`, `src/api/routes/internal_links.py`, `tests/test_api_internal_links.py`  
**Started**: 2026-09-06T20:02:00+01:00  
**Completed**: 2026-09-06T20:05:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `ac0577c5-ed8e-46e3-a9de-8a41cbe2ddc5/task-10`)  
**Related**: TASK-081 (Competitor Diffing), TASK-079 (Cannibalization Engine), TASK-078 (Content Audit Engine)  

---

## 1. Goal & Requirements
1. **Internal Linking & Topic Cluster Engine (`src/api/internal_link_engine.py`)**:
   - Pure Python standard library implementation (zero external heavy dependencies).
   - Evaluates a target candidate page against a site's page corpus:
     1. **Outgoing Link Opportunities**:
        - Recommends pages in corpus that target should link out to based on keyword containment and topical relevance.
        - Generates natural, diversified anchor text options (`exact_match`, `partial_match`, `semantic_phrase`).
     2. **Incoming Backlink Opportunities**:
        - Identifies existing corpus pages that should be updated to link back to the target page to build page authority and indexability.
        - Provides context snippets and insertion directives.
     3. **Topic Cluster & Authority Graph Analysis**:
        - Classifies page role in topic cluster: `PILLAR_HUB`, `SPOKE`, or `SUPPORTING`.
        - Calculates cluster coherence score (0-100).
        - Flags orphan risk (pages with 0 incoming link candidates in the corpus).
     4. **Link Density & Distribution Guidance**:
        - Recommends optimal internal link count based on target word count (2-5 links per 1,000 words).
        - Prevents over-optimization by enforcing anchor text diversity guidelines.

2. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `AnchorTextType`: Enum (`exact_match`, `partial_match`, `semantic_phrase`).
   - `AnchorTextOption`: Model with `anchor_text`, `anchor_type`, `suggested_context`.
   - `InternalLinkRecommendation`: Model with `source_id`, `source_url`, `target_id`, `target_url`, `target_title`, `relevance_score`, `direction`, `primary_anchor`, `anchor_options`, `reasoning`.
   - `ClusterRole`: Enum (`pillar_hub`, `spoke`, `supporting`).
   - `ClusterAnalysis`: Model with `assigned_role`, `pillar_candidate_id`, `spoke_count`, `cluster_coherence_score`, `is_orphan_risk`.
   - `InternalLinkRequest`: Model with `target_page`, `corpus`, `target_content`, `target_word_count`, `max_outgoing`, `max_incoming`.
   - `InternalLinkResponse`: Model with `target_id`, `target_url`, `outgoing_recommendations`, `incoming_recommendations`, `cluster_analysis`, `recommended_link_count`, `generated_at`.

3. **REST Endpoints (`src/api/routes/internal_links.py`)**:
   - `POST /api/v1/links/recommendations`: Compute bidirectional internal linking recommendations and cluster analysis.
   - `GET /api/v1/links/rules`: Retrieve internal linking density standards, anchor text distribution guidelines, and cluster hierarchy rules.

4. **Verification Gates**:
   - Statement coverage >60% on `src/api/internal_link_engine.py` and `src/api/routes/internal_links.py`.
   - Unit & integration tests in `tests/test_api_internal_links.py`.
   - Negative and error-handling tests.
   - Zero regressions across the full regression test pack (254+ tests).

---

## 5. Verification & Test Evidence
- **Suite**: `tests/test_api_internal_links.py`
- **Result**: **12/12 PASSED** in 49.09s.
- **Statement Coverage**:
  | File | Statements | Missed | Coverage | Gate (>60%) |
  |------|------------|--------|----------|-------------|
  | `src/api/internal_link_engine.py` | 155 | 5 | **97%** | PASSED |
  | `src/api/routes/internal_links.py` | 14 | 2 | **86%** | PASSED |
  | **Combined** | **169** | **7** | **96%** | **PASSED** |

- **Full 19-Suite Regression Verification**:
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
  - `tests/test_api_competitor_diff.py`
  - `tests/test_api_internal_links.py`
  - **Result**: **266/266 PASSED with zero failures** in 31.85s.

