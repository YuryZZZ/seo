# TASK-092: Real-Time SERP Volatility, Algorithm Fluctuation & Rank Anomaly Engine

**Status**: DONE  
**Component**: `src/api/serp_volatility_engine.py`, `src/api/schemas.py`, `src/api/routes/serp_volatility.py`, `tests/test_api_serp_volatility.py`  
**Started**: 2026-09-06T20:44:30+01:00  
**Completed**: 2026-09-06T20:47:45+01:00  
**Schedule**: `0 * * * *` (Standing hourly cron daemon active: `ac0577c5-ed8e-46e3-a9de-8a41cbe2ddc5/task-10`)  
**Related**: TASK-081 (SERP Competitor Diffing), TASK-087 (GEO Simulator), TASK-091 (Crawler Logs)  

---

## 1. Goal & Requirements
1. **SERP Volatility Engine (`src/api/serp_volatility_engine.py`)**:
   - Computes weighted SERP turbulence index on a 0.0 - 10.0 scale:
     * `CALM` (0.0 - 2.9): Baseline organic stability.
     * `MODERATE` (3.0 - 4.9): Typical day-to-day ranking shifts.
     * `HIGH` (5.0 - 7.9): Significant search turbulence / algorithmic rollout in progress.
     * `STORMY` (8.0 - 10.0): Unprecedented upheaval (e.g. Major Google Core Update, Helpful Content re-indexing).
   - Position delta classification:
     * `improved`: Rank improved significantly (e.g., +3 positions or more).
     * `declined`: Rank dropped significantly (e.g., -3 positions or more).
     * `stable`: Minimal movement (-2 to +2 positions).
     * `new_entrant`: Previously unranked keyword entered top 100.
     * `lost_from_top_100`: Previously ranked keyword dropped completely beyond rank 100.
     * `ai_displaced`: Organic position maintained or slightly adjusted, but pixel position dropped due to newly injected AI Overviews or SERP feature blocks.
   - Anomaly Detection (Statistical Z-Score & IQR):
     * Computes mean position delta ($\mu$) and standard deviation ($\sigma$).
     * Detects anomalous keywords with $|z| \ge 2.0$ or $>10$ position drop.
   - Root-Cause Attribution Heuristics:
     * Distinguishes between Site-Wide Technical Drop vs Macro Algorithmic Update vs SERP Layout Mutation.
   - Actionable remediation plans for diagnosed anomalies.

2. **Pydantic Schemas (`src/api/schemas.py`)**:
   - `VolatilitySeverity` (Enum: `calm`, `moderate`, `high`, `stormy`)
   - `RankChangeType` (Enum: `improved`, `declined`, `stable`, `new_entrant`, `lost_from_top_100`, `ai_displaced`)
   - `KeywordRankSnapshot` (Model)
   - `RankAnomalyItem` (Model)
   - `SerpVolatilityAnalyzeRequest` (Model)
   - `SerpVolatilityAnalyzeResponse` (Model)
   - `SerpVolatilityThresholdsResponse` (Model)

3. **FastAPI Endpoints (`src/api/routes/serp_volatility.py`)**:
   - `POST /api/v1/serp-volatility/analyze`: Analyzes rank deltas, computes index, and flags anomalies.
   - `GET /api/v1/serp-volatility/thresholds`: Returns reference volatility scale, severity bands, and statistical anomaly criteria.

4. **Verification Gates**:
   - >60% statement coverage on changed code. (Achieved: 96% combined, 100% routes).
   - 100% pass rate in `tests/test_api_serp_volatility.py` (16/16 passed).
   - Zero regressions across full multi-suite test suite (411/411 passed).

---

## 5. Verification Evidence
- **Unit & Integration Tests**: `tests/test_api_serp_volatility.py` -> 16/16 PASSED in 17.71s.
- **Coverage Report**:
  * `src/api/routes/serp_volatility.py`: 100% statement coverage (28/28 statements)
  * `src/api/serp_volatility_engine.py`: 95% statement coverage (174/183 statements)
  * Total combined: 96% (202/211 statements)
- **Full API Multi-Suite Regression**: 411/411 PASSED across 28 suites with 0 failures in 21.32s.
- **Core Pipeline Regression**: 60/60 PASSED in 78.61s with 0 failures.
- **Total Verification Count**: 471/471 PASSED across the system with 0 regressions.
