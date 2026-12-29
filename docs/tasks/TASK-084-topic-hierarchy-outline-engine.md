# TASK-084: Topic Hierarchy & Semantic Content Outline Architect Engine

**Status**: DONE  
**Component**: `src/api/outline_engine.py`, `src/api/schemas.py`, `src/api/routes/outlines.py`, `tests/test_api_outlines.py`  
**Started**: 2026-09-06T20:08:00+01:00  
**Completed**: 2026-09-06T20:12:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `7c8a40b3-f9fe-4c6f-ad88-64e16c599024/task-26`)  
**Related**: TASK-083 (Schema.org & GEO Knowledge Graph), TASK-082 (Internal Linking), TASK-081 (Competitor Diffing), TASK-078 (Content Audit)  

---

## 1. Goal & Requirements
1. **Semantic Content Outline Architect Engine (`src/api/outline_engine.py`)**:
   - Pure Python standard library implementation (zero heavy external dependencies).
   - Generates high-authority, search-optimized and GEO-ready content outlines and briefs:
     1. **Heading Hierarchy (H1 -> H2 -> H3 -> H4)**:
        - Auto-crafts high-CTR H1 headlines with target keywords and search intent modifiers.
        - Structures comprehensive H2 parent sections based on search intent (`informational`, `commercial`, `transactional`, `navigational`, `comparison`).
        - Enforces >50% question-based H2 headings for PAA (People Also Ask), voice search, and AI Overview snippet capture.
        - Generates subtopic H3s and granular checklist/FAQ H4s.
     2. **Snippet Bait Injection**:
        - Places high-converting snippet baits directly beneath optimal headings:
          - `definition_paragraph` (concise 40-60 word authoritative answer).
          - `comparison_table` (structured markdown/HTML tabular comparisons).
          - `ordered_steps` (numbered chronological implementation instructions).
          - `bullet_list` (key features, criteria, takeaways).
          - `faq_accordion` (concise Q&A pairs directly mapped to PAA).
     3. **Granular Word Count Budget Allocation**:
        - Distributes total target word count across intro (10%), core topical sections (75%), and conclusion/FAQs (15%).
     4. **Outline Quality & GEO Readiness Scoring (0 to 100)**:
        - Weighted composite audit:
          - Heading Depth & Balance (25%)
          - Question-Based Coverage (25%, target >= 50%)
          - Snippet Bait Density & Variety (25%)
          - Keyword & Intent Distribution (25%)
     5. **Markdown Content Brief Export**:
        - Formats the complete architecture into production-ready Markdown with word count targets, guidance notes, and writing prompts.

2. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `HeadingLevel`: Enum (`h1`, `h2`, `h3`, `h4`).
   - `SnippetBaitType`: Enum (`definition_paragraph`, `comparison_table`, `ordered_steps`, `bullet_list`, `faq_accordion`).
   - `SnippetBaitSpec`: Model (`bait_type`, `placement_heading`, `description`, `target_query`).
   - `OutlineHeadingNode`: Model (`level`, `title`, `is_question`, `target_word_count`, `target_keywords`, `snippet_bait`, `subheadings`).
   - `OutlineGenerateRequest`: Model (`topic`, `primary_keyword`, `secondary_keywords`, `target_word_count`, `search_intent`, `include_faq`, `include_comparison_table`, `competitor_headings`, `target_audience`).
   - `OutlineGenerateResponse`: Model (`topic`, `primary_keyword`, `title`, `meta_description`, `headings`, `snippet_baits`, `total_target_words`, `outline_quality_score`, `markdown_outline`, `generated_at`).
   - `OutlineScoreRequest`: Model (`headings`, `primary_keyword`, `search_intent`).
   - `OutlineScoreResponse`: Model (`quality_score`, `question_percentage`, `heading_count`, `issues`, `recommendations`).

3. **REST Endpoints (`src/api/routes/outlines.py`)**:
   - `POST /api/v1/outlines/generate`: Generate complete outline & content brief with snippet baits and word count budgets.
   - `POST /api/v1/outlines/score`: Evaluate an arbitrary heading list against SEO/GEO outline quality standards.
   - `GET /api/v1/outlines/templates`: Retrieve structural outline templates by search intent.

---

## 4. Verification Evidence
- **Suite**: `tests/test_api_outlines.py` -> **17/17 PASSED** in 20.30s.
- **Statement Coverage**:
  | File | Statements | Missed | Coverage | Gate (>60%) |
  |------|------------|--------|----------|-------------|
  | `src/api/outline_engine.py` | 180 | 12 | **93%** | PASSED |
  | `src/api/routes/outlines.py` | 24 | 0 | **100%** | PASSED |
  | **Combined** | **204** | **12** | **94%** | **PASSED** |

- **Full 21-Suite Regression Verification**:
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
  - `tests/test_api_schema_validator.py`
  - `tests/test_api_outlines.py`
  - **Result**: **297/297 PASSED with zero failures** in 22.53s.

