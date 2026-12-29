# TASK-081: Real-Time SERP Competitor Diffing & Structural Gap Analysis Engine

**Status**: DONE  
**Component**: `src/api/competitor_diff_engine.py`, `src/api/schemas.py`, `src/api/routes/competitors.py`, `tests/test_api_competitor_diff.py`  
**Started**: 2026-09-06T19:56:00+01:00  
**Completed**: 2026-09-06T20:02:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `7c8a40b3-f9fe-4c6f-ad88-64e16c599024/task-26`)  
**Related**: TASK-079 (Cannibalization Engine), TASK-078 (Content Audit Engine), TASK-077 (Job Result Export)  

---

## 1. Goal & Requirements
1. **SERP Competitor Diffing & Structural Gap Engine (`src/api/competitor_diff_engine.py`)**:
   - Pure Python standard library implementation (zero external heavy dependencies).
   - Compares candidate/target article against top-ranking SERP competitors.
   - Core analytics and diffing dimensions:
     1. **Word Count Benchmark**:
        - Computes competitor average, median, minimum, maximum.
        - Calculates deficit or surplus vs competitor median.
        - Evaluates status (`DEFICIT`, `OPTIMAL`, `EXCESS`).
     2. **Heading Gap & Topical Subtopic Extraction**:
        - Clusters competitor headings into subtopic themes.
        - Identifies subtopics present across multiple competitors that candidate page is missing.
        - Identifies unique angles present only in the target candidate page.
     3. **Feature Matrix & GEO Signals Diff**:
        - FAQ presence: target vs competitor adoption percentage.
        - Schema.org markup types: identifies schema types used by competitors that target lacks.
        - Snippet bait formatting: bullet lists, comparison tables, BLUF blocks.
     4. **Structural Gap Scoring (0.0 to 100.0)**:
        - Weighted composite score measuring how competitive target content is against the SERP pack.
     5. **Prioritized Actionable Recommendations**:
        - Categorized by priority (`HIGH`, `MEDIUM`, `LOW`) with concrete remediation steps.

2. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `TargetPageSnapshot` & `CompetitorPageSnapshot`.
   - `WordCountBenchmark`.
   - `HeadingGapItem`.
   - `FeatureMatrixGap`.
   - `CompetitorDiffReport`.
   - `CompetitorDiffRequest`.

3. **REST Endpoints (`src/api/routes/competitors.py`)**:
   - `POST /api/v1/competitors/diff`: Diff target page against a list of competitor snapshots.
   - `GET /api/v1/competitors/rules`: Retrieve benchmark rules, weights, and scoring thresholds.

4. **Verification Gates**:
   - Statement coverage >60% on `src/api/competitor_diff_engine.py` and `src/api/routes/competitors.py`.
   - Unit & integration tests in `tests/test_api_competitor_diff.py`.
   - Negative and error-handling tests.
   - Zero regressions across the full regression test pack (237+ tests).

---

## 5. Verification & Test Evidence
- **Suite**: `tests/test_api_competitor_diff.py`
- **Result**: **17/17 PASSED** in 32.12s.
- **Statement Coverage**:
  | File | Statements | Missed | Coverage | Gate (>60%) |
  |------|------------|--------|----------|-------------|
  | `src/api/competitor_diff_engine.py` | 191 | 10 | **95%** | PASSED |
  | `src/api/routes/competitors.py` | 17 | 3 | **82%** | PASSED |
  | **Combined** | **208** | **13** | **94%** | **PASSED** |

- **Full 18-Suite Regression Verification**:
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
  - **Result**: **254/254 PASSED with zero failures** in 26.02s.

