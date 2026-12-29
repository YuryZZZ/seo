# TASK-112: Competitor Semantic Content Gap, Keyword Deficit & Topical Authority Opportunity Engine

**Status**: COMPLETED  
**Component**: `src/api/content_gap_engine.py`, `src/api/schemas.py`, `src/api/routes/content_gap.py`, `tests/test_api_content_gap.py`  
**Started**: 2026-09-07T10:05:00+01:00  
**Completed**: 2026-09-07T10:10:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `536f5806-f849-4c78-b152-068e15567aae/task-27`)  
**Related**: TASK-081 (Competitor Diff Engine), TASK-102 (Information Gain & Freshness Engine), TASK-111 (PAA & Search Intent Engine)  
**Spec Reference**: `docs/PROJECT_SPEC.md` Section 5 (#5 Competitor Gap Analysis)

---

## 1. Goal & Architectural Requirements

1. **Multi-Competitor Content & Keyword Deficit Extraction**:
   - Ingest candidate target page text, headings, and URLs alongside 1 to $N$ competitor documents/pages.
   - Extract unigrams, bigrams, and trigrams using NLP tokenization, punctuation stripping, and stopword filtering.
   - Calculate competitor consensus percentage: ratio of competitors mentioning each key concept/phrase.

2. **Semantic Gap Categorization & Severity Scoring**:
   - Classify detected gaps across standard SEO dimensions:
     - `MISSING_CRITICAL_TOPIC`: Topic/entity present in $\ge 75\%$ of competitors or prominent in competitor headings, but entirely absent in target.
     - `KEYWORD_DEFICIT`: Crucial keyword/phrase present in $\ge 50\%$ of competitors with multiple mentions, but zero or minimal mentions in target.
     - `STRUCTURAL_DEFICIT`: Competitors utilize tables, lists, or step-by-step formats where the target lacks structured information.
     - `QUESTION_GAP`: Interrogative questions answered by multiple competitors that are absent from target page headings and body.
     - `FRESHNESS_DEFICIT`: Competitors incorporate temporal anchors (years, recent benchmarks) where target content is dated.
   - Assign severity: `HIGH`, `MEDIUM`, `LOW`.

3. **Topical Completeness & Opportunity Scoring**:
   - Compute `topical_completeness_score` (0.0 to 100.0) reflecting the topical parity of the target against SERP consensus.
   - Calculate individual gap `opportunity_score` (0.0 to 100.0) weighting competitor consensus, target absence, and ranking impact.
   - Calculate `word_count_deficit_pct` against average competitor length.

4. **Actionable Section-by-Section Content Recommendations**:
   - Synthesize specific `suggested_headings` addressing missed topics.
   - Formulate prioritized recommendations for editorial, structural, and semantic enhancements.

5. **Authoritative Standards Catalog**:
   - Expose information retrieval guidelines, TF-IDF/BM25 principles, Google Helpful Content criteria, and topical authority benchmarks.

6. **Verification Gates**:
   - $\ge 60\%$ statement coverage on new/changed code (achieved **100%**).
   - Negative, edge-case, and 400/422/500 error tests.
   - Multi-suite regression verification with 0 regressions (210/210 passed).

---

## 2. Verification Evidence

- **Unit & Integration Suite**: `tests/test_api_content_gap.py` (15 tests passed in 18.15s)
- **Coverage**:
  - `src/api/content_gap_engine.py`: 180/180 statements (**100% coverage**)
  - `src/api/routes/content_gap.py`: 18/18 statements (**100% coverage**)
  - **Combined Total**: 198/198 statements (**100% Statement Coverage**)
- **Multi-Suite Cross-Service Regression Run**:
  - Suites tested: `test_api_content_gap.py`, `test_api_paa.py`, `test_api_video_seo.py`, `test_api_local_seo.py`, `test_api_image_optimizer.py`, `test_api_sitemap.py`, `test_api_inp_loaf.py`, `test_api_cwv.py`
  - Total passed: **210 / 210 passed in 13.83s** (0 regressions)
