# TASK-087: AI Search & GEO Citation Propensity Simulator Engine

**Status**: DONE  
**Component**: `src/api/geo_simulator_engine.py`, `src/api/schemas.py`, `src/api/routes/geo.py`, `tests/test_api_geo.py`  
**Started**: 2026-09-06T20:20:00+01:00  
**Completed**: 2026-09-06T20:24:00+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `a12ea5b0-fca4-48c0-a764-8b4a69945499/task-16`)  
**Related**: TASK-086 (E-E-A-T Engine), TASK-085 (Sitemaps & Robots), TASK-084 (Content Outlines), TASK-083 (Schema.org Validation)  

---

## 1. Summary of Changes
1. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `GeoEngineTarget`: Enum (`all`, `google_ai_overview`, `perplexity`, `searchgpt`, `claude`).
   - `GeoCitationLikelihood`: Enum (`high`, `moderate`, `low`, `negligible`).
   - `GeoSignalBreakdown`: Model (direct answer, empirical data, structural extractability, information density).
   - `EnginePropensityScore`: Model with per-engine weighted scores and primary factors.
   - `GeoSimulationRequest`: Request schema with query, content, target engine, url, author.
   - `ExtractedFactProposition`: Factual propositions with confidence scores and numerical flags.
   - `GeoSimulationResponse`: Full simulation response with synthesized AI Overview and actionable recommendations.
   - `GeoGuidelineResponse`: Target industry benchmarks, extraction best practices, and penalty triggers.

2. **GEO Citation Propensity Engine (`src/api/geo_simulator_engine.py`)**:
   - Direct answer scoring with BLUF, definitional verb regex (`\b`), and query term coverage.
   - Empirical data density evaluation (percentages, currencies, metrics, research phrases).
   - Structural extractability detection (Markdown tables, lists, H1-H3 heading hierarchy).
   - Information density and promotional fluff penalty analyzer.
   - Factual proposition extractor and synthesized AI overview generator with footnote citations.
   - Weighted engine scores for Google AI Overviews, Perplexity, SearchGPT, and Claude.

3. **REST API Endpoints (`src/api/routes/geo.py` & `src/api/routes/__init__.py`)**:
   - `POST /api/v1/geo/simulate`: Executes simulation and returns comprehensive diagnostic breakdown.
   - `GET /api/v1/geo/guidelines`: Returns authoritative industry thresholds and recommendations.

---

## 2. Verification Evidence
- **Targeted Test Suite (`tests/test_api_geo.py`)**:
  - 14/14 unit and integration tests passed.
  - `src/api/routes/geo.py`: **100% statement coverage** (16/16 stmts).
  - `src/api/geo_simulator_engine.py`: **95% statement coverage** (213 stmts, 11 missed).
  - Combined: **95% statement coverage** (massively exceeds >60% gate).
- **Full API Regression Suite**:
  - Ran 23 API test suites across the repository.
  - **292/292 tests passed with 0 failures** in 22.52s.
