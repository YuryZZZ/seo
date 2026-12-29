# TASK-102: Semantic Content Decay, Google Information Gain & Evergreen Freshness Engine

**Status**: DONE  
**Completed**: 2026-09-06T22:16:00+01:00  
**Component**: `src/api/information_gain_engine.py`, `src/api/schemas.py`, `src/api/routes/information_gain.py`, `tests/test_api_information_gain.py`  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `c5574a7b-bb78-4c0f-bf18-2f503e04427d/task-31`)  
**Related**: TASK-081 (SERP Competitor Diffing), TASK-084 (Topic Hierarchy & Outlines), TASK-086 (E-E-A-T & Brand Authority), TASK-087 (GEO Citation Simulator), TASK-101 (Internal PageRank & Crawl Depth)  

---

## 1. Goal & Requirements
1. **Google Information Gain Patent Alignment (US 10,956,521 & US 11,599,576)**:
   - Evaluates whether a candidate document provides novel information relative to a corpus of competitor documents on the same query/topic.
   - Measures semantic overlap ratio (consensus baseline) vs unique information ratio.
   - Computes an overall **Information Gain Score** ($0.0 - 100.0$) categorized into:
     * `EXCEPTIONAL` ($\ge 85.0$): Abundant proprietary data, unique statistics, original insights.
     * `HIGH` ($70.0 - 84.9$): Meaningful differentiation from SERP consensus.
     * `MODERATE` ($50.0 - 69.9$): Basic parity with minor novel elements.
     * `LOW` ($< 50.0$): "Sea of sameness" regurgitation; high risk of SERP demotion.

2. **Novel Element Extraction**:
   - Identifies specific novel elements present in candidate text that are missing from competitor baselines:
     * Unique statistical data points or empirical figures.
     * Novel subheadings / structural angles.
     * Original case study or primary research references.
     * Distinctive terminology and proprietary definitions.

3. **Semantic Content Decay & QDF Freshness Modeling**:
   - Implements Query Deserves Freshness (QDF) topic half-life modeling:
     * `BREAKING_NEWS`: $\lambda = \ln(2) / 7$ (half-life of 7 days).
     * `RAPID_EVOLUTION`: $\lambda = \ln(2) / 90$ (half-life of 90 days, e.g. AI, SEO, tech frameworks).
     * `CYCLICAL_ANNUAL`: $\lambda = \ln(2) / 365$ (half-life of 365 days, e.g. yearly guides, tax laws).
     * `EVERGREEN`: $\lambda = \ln(2) / 1095$ (half-life of ~3 years, e.g. foundational math, history).
   - Computes **Content Decay Risk Score** ($0.0 - 100.0$) and urgency classification:
     * `CRITICAL_REFRESH`: Severe decay; out-of-date information damaging rankings.
     * `SCHEDULED_UPDATE`: Moderate decay; update needed within normal publishing cycle.
     * `STABLE`: Retains strong freshness.
     * `EVERGREEN`: Minimal time sensitivity.

4. **Outdated Signal Detection**:
   - Scans candidate text and headings for obsolete year references (e.g. $\le \text{reference\_year} - 2$).
   - Detects stale phrases ("as of recently", "upcoming in 2022", "in the new year 2020", "at the time of writing").
   - Flags unrefreshed statistic markers and dead timeline projections.

5. **Differentiation & Refresh Strategy Generator**:
   - Generates concrete, prescriptive recommendations to elevate information gain score and reverse decay.
   - Formulates specific content additions (original benchmarks, counter-narrative expert opinions, updated year markers).

6. **FastAPI Endpoints**:
   - `POST /api/v1/information-gain/audit`: Full Information Gain, Fluff & Freshness audit with optional competitor corpus.
   - `POST /api/v1/information-gain/freshness-decay`: Dedicated freshness decay & outdatedness analysis.
   - `POST /api/v1/information-gain/compare`: Multi-competitor consensus discounting & fact density benchmarking.
   - `GET /api/v1/information-gain/catalog`: Authoritative directory of QDF benchmarks, Google patent principles, and differentiation playbooks.

7. **Verification Gates**:
   - Coverage $\ge 60\%$ statement coverage on new/changed code (targeting $>95\%$).
   - 100% pass rate in `tests/test_api_information_gain.py`.
   - Multi-suite regression verification with 0 failures across technical SEO & GEO engines.

---

- **Command**: `python -m pytest tests/test_api_information_gain.py -v --cov=src.api.information_gain_engine --cov=src.api.routes.information_gain --cov-report=term-missing`
- **Result**: `43 passed in 30.72s (100% pass rate)`
- **Statement Coverage**:
  * `src/api/information_gain_engine.py`: **95%** (322/338 statements)
  * `src/api/routes/information_gain.py`: **98%** (55/56 statements)
  * Total Changed Lines Coverage: **96%** (377/394 statements, exceeds >60% L2 policy requirement)

### Full Regression Test Suite
- **Command**: `python -m pytest tests/test_api_geo_optimizer.py tests/test_api_information_gain.py tests/test_api_pagerank.py tests/test_api_dom_rendering.py tests/test_api_edge_prerender.py tests/test_api_mobile_parity.py tests/test_api_cdn.py tests/test_api_canonical.py tests/test_api_redirects.py -v`
- **Result**: `328 passed, 1 warning in 26.45s (0 regressions)`
