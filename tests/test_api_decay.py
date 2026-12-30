"""
Tests for Enterprise Content Decay, Freshness Scoring & Refresh Strategy (TASK-117).
Covers EnterpriseContentDecayEngine, REST API endpoints, edge cases, and backward compatibility.
"""

import pytest
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.api.main import app
from src.decay import (
    ContentDecayAnalyzer,
    ContentRefreshStrategy,
    DiffComparisonTool,
    EnterpriseContentDecayEngine,
)
from src.api.schemas import (
    DecayRiskTier,
    DecayIndustryVertical,
    DecayPrimaryDriver,
    PageDecayInput,
    DecayAuditRequest,
    DecayAuditResponse,
    RefreshStrategyRequest,
    RefreshStrategyResponse,
    ContentDiffRequest,
    ContentDiffResponse,
    DecayStandardsResponse,
)
from src.api.routes.decay import (
    audit_content_decay,
    generate_refresh_strategy_endpoint,
    compute_content_diff_endpoint,
    get_decay_standards_endpoint,
)


@pytest.fixture
def client():
    return TestClient(app)


# ==============================================================================
# Unit Tests: EnterpriseContentDecayEngine
# ==============================================================================

class TestEnterpriseContentDecayEngine:
    def test_audit_decay_basic_flow(self):
        req = DecayAuditRequest(
            pages=[
                PageDecayInput(
                    url="https://example.com/guide-2023",
                    title="Best SEO Tools in 2023",
                    content="In 2023, SEO tools were very important.",
                    focus_keyword="seo tools",
                    last_modified_iso=(datetime.now(timezone.utc) - timedelta(days=200)).isoformat(),
                    current_30_clicks=50,
                    baseline_90_clicks=600,  # 30d equiv = 200. Drop: (200-50)/200 = 75%
                    current_30_impressions=500,
                    baseline_90_impressions=6000,
                    current_position=12.5,
                    baseline_position=4.2,  # slip = 8.3
                ),
                PageDecayInput(
                    url="https://example.com/fresh-post",
                    title="Modern AI Techniques",
                    content="Latest models in 2026 are highly performant.",
                    focus_keyword="ai techniques",
                    last_modified_iso=datetime.now(timezone.utc).isoformat(),
                    current_30_clicks=300,
                    baseline_90_clicks=900,  # 30d equiv = 300. Drop = 0%
                ),
            ],
            vertical=DecayIndustryVertical.TECH_AI,
        )

        res = EnterpriseContentDecayEngine.audit_decay(req)
        assert isinstance(res, DecayAuditResponse)
        assert res.total_pages_analyzed == 2
        assert res.decaying_pages_count >= 1
        assert res.effective_half_life_days == 60.0  # Tech AI preset

        guide_report = next(p for p in res.decay_queue if "guide-2023" in p.url)
        assert guide_report.decay_score > 0.6
        assert guide_report.ranking_slip == 8.3
        assert 2023 in guide_report.outdated_year_references
        assert guide_report.traffic_drop_pct < -50.0
        assert guide_report.risk_tier in (DecayRiskTier.CRITICAL_EMERGENCY, DecayRiskTier.HIGH_DECAY)
        assert guide_report.urgency_rank == 1
        assert len(guide_report.recommended_refresh_actions) > 0

    def test_audit_decay_custom_half_life_and_verticals(self):
        req_custom = DecayAuditRequest(
            pages=[
                PageDecayInput(
                    url="https://example.com/article",
                    last_modified_iso=(datetime.now(timezone.utc) - timedelta(days=50)).isoformat(),
                    current_30_clicks=100,
                    baseline_90_clicks=300,
                )
            ],
            custom_half_life_days=45.0,
        )
        res_custom = EnterpriseContentDecayEngine.audit_decay(req_custom)
        assert res_custom.effective_half_life_days == 45.0

    def test_audit_decay_invalid_date_fallback(self):
        req = DecayAuditRequest(
            pages=[
                PageDecayInput(
                    url="https://example.com/corrupt-date",
                    title=None,
                    last_modified_iso="NOT_A_VALID_ISO_DATE",
                    current_30_clicks=10,
                    baseline_90_clicks=300,
                )
            ]
        )
        res = EnterpriseContentDecayEngine.audit_decay(req)
        assert res.total_pages_analyzed == 1
        assert res.decay_queue[0].title == "Corrupt Date"
        assert res.decay_queue[0].days_since_modification >= 360

    def test_audit_decay_no_baseline_clicks(self):
        req = DecayAuditRequest(
            pages=[
                PageDecayInput(
                    url="https://example.com/zero-traffic",
                    last_modified_iso=datetime.now(timezone.utc).isoformat(),
                    current_30_clicks=0,
                    baseline_90_clicks=0,
                )
            ]
        )
        res = EnterpriseContentDecayEngine.audit_decay(req)
        assert res.decay_queue == []  # Under default threshold of 0.20
        assert res.stable_count == 1

    def test_audit_decay_primary_drivers(self):
        # Driver: OUTDATED_YEAR_MARKERS (Fresh content, but contains 2022)
        outdated_driver = EnterpriseContentDecayEngine._determine_primary_driver(
            traffic_drop_ratio=0.1, time_decay_factor=0.2, outdated_years=[2022]
        )
        assert outdated_driver == DecayPrimaryDriver.OUTDATED_YEAR_MARKERS

        # Driver: TRAFFIC_COLLAPSE
        traffic_driver = EnterpriseContentDecayEngine._determine_primary_driver(
            traffic_drop_ratio=0.8, time_decay_factor=0.3, outdated_years=[]
        )
        assert traffic_driver == DecayPrimaryDriver.TRAFFIC_COLLAPSE

        # Driver: TEMPORAL_AGING
        aging_driver = EnterpriseContentDecayEngine._determine_primary_driver(
            traffic_drop_ratio=0.2, time_decay_factor=0.7, outdated_years=[]
        )
        assert aging_driver == DecayPrimaryDriver.TEMPORAL_AGING

        # Driver: BALANCED_DECAY
        balanced_driver = EnterpriseContentDecayEngine._determine_primary_driver(
            traffic_drop_ratio=0.4, time_decay_factor=0.4, outdated_years=[]
        )
        assert balanced_driver == DecayPrimaryDriver.BALANCED_DECAY

    def test_audit_decay_risk_tier_classification(self):
        # CRITICAL_EMERGENCY
        assert EnterpriseContentDecayEngine._classify_risk_tier(0.75, 0.5, 30) == DecayRiskTier.CRITICAL_EMERGENCY
        assert EnterpriseContentDecayEngine._classify_risk_tier(0.40, 0.7, 90) == DecayRiskTier.CRITICAL_EMERGENCY

        # HIGH_DECAY
        assert EnterpriseContentDecayEngine._classify_risk_tier(0.55, 0.4, 30) == DecayRiskTier.HIGH_DECAY

        # MODERATE_DECAY
        assert EnterpriseContentDecayEngine._classify_risk_tier(0.40, 0.3, 30) == DecayRiskTier.MODERATE_DECAY

        # FRESHNESS_AT_RISK
        assert EnterpriseContentDecayEngine._classify_risk_tier(0.25, 0.1, 30) == DecayRiskTier.FRESHNESS_AT_RISK
        assert EnterpriseContentDecayEngine._classify_risk_tier(0.15, 0.1, 200) == DecayRiskTier.FRESHNESS_AT_RISK

        # STABLE_EVERGREEN
        assert EnterpriseContentDecayEngine._classify_risk_tier(0.10, 0.05, 30) == DecayRiskTier.STABLE_EVERGREEN

    def test_generate_page_remediations(self):
        # Multiple triggers
        recs = EnterpriseContentDecayEngine._generate_page_remediations(
            risk_tier=DecayRiskTier.CRITICAL_EMERGENCY,
            primary_driver=DecayPrimaryDriver.TRAFFIC_COLLAPSE,
            outdated_years=[2022, 2024],
            ranking_slip=4.5,
            traffic_drop_pct=-75.0,
        )
        assert any("Purge outdated year markers" in r for r in recs)
        assert any("Severe traffic drop" in r for r in recs)
        assert any("SERP ranking dropped" in r for r in recs)
        assert any("IndexNow" in r for r in recs)

        # Minor polish trigger
        minor_recs = EnterpriseContentDecayEngine._generate_page_remediations(
            risk_tier=DecayRiskTier.STABLE_EVERGREEN,
            primary_driver=DecayPrimaryDriver.BALANCED_DECAY,
            outdated_years=[],
            ranking_slip=None,
            traffic_drop_pct=0.0,
        )
        assert any("routine polish" in r for r in minor_recs)

        # High/moderate scheduled sprint trigger
        high_recs = EnterpriseContentDecayEngine._generate_page_remediations(
            risk_tier=DecayRiskTier.HIGH_DECAY,
            primary_driver=DecayPrimaryDriver.TEMPORAL_AGING,
            outdated_years=[],
            ranking_slip=None,
            traffic_drop_pct=-20.0,
        )
        assert any("14-day sprint" in r for r in high_recs)

    def test_generate_refresh_strategy_effort_levels(self):
        # Low Effort
        short_req = RefreshStrategyRequest(
            url="https://example.com/short",
            current_content="Short overview of basics.",
            focus_keyword="basics",
        )
        short_res = EnterpriseContentDecayEngine.generate_refresh_strategy(short_req)
        assert "Low" in short_res.estimated_effort
        assert "2026" in short_res.refresh_prompt

        # Medium Effort
        medium_req = RefreshStrategyRequest(
            url="https://example.com/medium",
            current_content="Word " * 900,
            focus_keyword="scaling",
            missing_lsi=["Kubernetes", "Docker"],
            outdated_terms=["Docker Swarm"],
        )
        medium_res = EnterpriseContentDecayEngine.generate_refresh_strategy(medium_req)
        assert "Medium" in medium_res.estimated_effort
        assert any("Kubernetes, Docker" in inst for inst in medium_res.editorial_instructions)
        assert any("Docker Swarm" in inst for inst in medium_res.editorial_instructions)

        # High Effort
        long_req = RefreshStrategyRequest(
            url="https://example.com/long",
            current_content="In 2021, 2022, and 2023 " + ("Word " * 2100),
            focus_keyword="enterprise cloud",
            missing_lsi=["FinOps", "Multi-cloud", "Zero-trust", "eBPF", "Terraform", "GitOps"],
        )
        long_res = EnterpriseContentDecayEngine.generate_refresh_strategy(long_req)
        assert "High" in long_res.estimated_effort
        assert 2021 in long_res.detected_stale_years

    def test_compute_content_diff_verdicts(self):
        # Identical
        identical_res = EnterpriseContentDecayEngine.compute_content_diff(
            ContentDiffRequest(original_content="Line 1\nLine 2", updated_content="Line 1\nLine 2")
        )
        assert "Identical" in identical_res.freshness_verdict
        assert identical_res.change_density_pct == 0.0
        assert identical_res.word_count_delta == 0

        # Significant Refresh
        sig_res = EnterpriseContentDecayEngine.compute_content_diff(
            ContentDiffRequest(
                original_content="Old line 1\nOld line 2\nOld line 3\nOld line 4",
                updated_content="New line 1 with substantial extra details\nNew line 2 with expansive facts\nNew line 3\nNew line 4\nNew line 5",
            )
        )
        assert "Significant Refresh" in sig_res.freshness_verdict
        assert sig_res.added_lines_count > 0
        assert sig_res.word_count_delta > 0
        assert sig_res.unified_diff != ""
        assert len(sig_res.detailed_diff_lines) > 0

        # Moderate Polish
        mod_res = EnterpriseContentDecayEngine.compute_content_diff(
            ContentDiffRequest(
                original_content="Item one is fine.\nItem two is solid.\nItem three is unchanged.\nItem four is unchanged.\nItem five is unchanged.",
                updated_content="Item one is fine and improved.\nItem two is updated.\nItem three is unchanged.\nItem four is unchanged.\nItem five is unchanged.",
            )
        )
        assert "Moderate Polish" in mod_res.freshness_verdict or "Significant Refresh" in mod_res.freshness_verdict

        # Minor Tweak
        minor_res = EnterpriseContentDecayEngine.compute_content_diff(
            ContentDiffRequest(
                original_content="\n".join([f"Long paragraph number {i} with many steady unchanging words." for i in range(25)]),
                updated_content="\n".join([f"Long paragraph number {i} with many steady unchanging words." for i in range(24)]) + "\nLong paragraph number 24 with many steady unchanging words.",
            )
        )
        assert "Identical" in minor_res.freshness_verdict or "Minor Tweak" in minor_res.freshness_verdict

    def test_get_decay_standards(self):
        standards = EnterpriseContentDecayEngine.get_decay_standards()
        assert isinstance(standards, DecayStandardsResponse)
        assert "tech_ai" in standards.vertical_half_life_days
        assert standards.vertical_half_life_days["tech_ai"] == 60.0
        assert "critical_emergency" in standards.risk_tier_thresholds
        assert "exponential_time_decay" in standards.decay_formulas
        assert "general_evergreen" in standards.recommended_refresh_frequencies


# ==============================================================================
# Route Integration Tests: FastAPI Endpoints
# ==============================================================================

class TestDecayRoutes:
    def test_route_audit_content_decay(self, client):
        payload = {
            "pages": [
                {
                    "url": "https://example.com/decayed-article",
                    "title": "Old Article Title",
                    "content": "Outdated text written back in 2023.",
                    "focus_keyword": "old article",
                    "last_modified_iso": (datetime.now(timezone.utc) - timedelta(days=150)).isoformat(),
                    "current_30_clicks": 20,
                    "baseline_90_clicks": 300,
                    "current_30_impressions": 200,
                    "baseline_90_impressions": 3000,
                    "current_position": 9.5,
                    "baseline_position": 5.0,
                }
            ],
            "vertical": "marketing_seo",
            "traffic_weight": 0.6,
            "time_weight": 0.4,
            "minimum_decay_threshold": 0.1,
        }
        resp = client.post("/api/v1/decay/audit", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_pages_analyzed"] == 1
        assert len(data["decay_queue"]) == 1
        assert data["effective_half_life_days"] == 180.0
        assert "Old Article Title" in data["decay_queue"][0]["title"]

    def test_route_audit_empty_pages_error(self, client):
        resp = client.post("/api/v1/decay/audit", json={"pages": []})
        assert resp.status_code == 422

    def test_route_refresh_strategy(self, client):
        payload = {
            "url": "https://example.com/page-to-refresh",
            "current_content": "Guide to building cloud applications in 2024 with modern stacks.",
            "focus_keyword": "cloud applications",
            "missing_lsi": ["Serverless", "Kubernetes"],
            "target_year": 2026,
            "outdated_terms": ["Bower"],
        }
        resp = client.post("/api/v1/decay/refresh-strategy", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["focus_keyword"] == "cloud applications"
        assert data["target_year"] == 2026
        assert 2024 in data["detected_stale_years"]
        assert "Serverless" in data["lsi_injection_targets"]
        assert "refresh_prompt" in data

    def test_route_refresh_strategy_empty_content_error(self, client):
        resp = client.post(
            "/api/v1/decay/refresh-strategy",
            json={"url": "https://example.com/empty", "current_content": "    ", "focus_keyword": "test"},
        )
        assert resp.status_code == 422

    def test_route_compute_diff(self, client):
        payload = {
            "original_content": "Introduction\nSection 1\nConclusion",
            "updated_content": "Introduction\nSection 1 updated\nSection 2 new\nConclusion",
            "context_lines": 2,
        }
        resp = client.post("/api/v1/decay/diff", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["added_lines_count"] > 0
        assert "unified_diff" in data
        assert len(data["detailed_diff_lines"]) > 0

    def test_route_standards(self, client):
        resp = client.get("/api/v1/decay/standards")
        assert resp.status_code == 200
        data = resp.json()
        assert "vertical_half_life_days" in data
        assert "risk_tier_thresholds" in data
        assert "decay_formulas" in data
        assert "recommended_refresh_frequencies" in data

    @pytest.mark.asyncio
    async def test_direct_async_route_coverage(self):
        # Direct async test of empty pages exception
        req_empty = DecayAuditRequest.model_construct(pages=[])
        with pytest.raises(HTTPException) as exc_info:
            await audit_content_decay(req_empty)
        assert exc_info.value.status_code == 422

        # Direct async test of empty content exception
        strategy_empty = RefreshStrategyRequest.model_construct(
            url="https://example.com", current_content="   ", focus_keyword="test"
        )
        with pytest.raises(HTTPException) as exc_info:
            await generate_refresh_strategy_endpoint(strategy_empty)
        assert exc_info.value.status_code == 422

        # Direct async tests of standard routes
        standards_resp = await get_decay_standards_endpoint()
        assert standards_resp.vertical_half_life_days["tech_ai"] == 60.0

        diff_req = ContentDiffRequest(original_content="A\nB", updated_content="A\nC")
        diff_resp = await compute_content_diff_endpoint(diff_req)
        assert diff_resp.added_lines_count == 1

    def test_legacy_refresh_not_found(self, client):
        resp = client.post(
            "/api/v1/decay/refresh",
            json={"url": "https://example.com/non-existent-page", "missing_lsi": [], "target_year": 2026},
        )
        assert resp.status_code == 404

    def test_legacy_analyzer_edge_cases(self):
        analyzer = ContentDecayAnalyzer()
        # Invalid date handling (falls back to 365 days ago)
        decay = analyzer.calculate_time_decay("invalid-date-string")
        assert 0.70 < decay < 0.80
        # Zero baseline clicks handling
        assert analyzer.calculate_traffic_drop(current_30_clicks=50, baseline_90_clicks=0) == 0.0

    def test_llm_refresh_strategy_branches(self):
        class MockLLMSuccess:
            def generate(self, prompt, temperature=0.5, max_tokens=2500):
                return "Successfully refreshed by LLM in 2026."

        class MockLLMFailure:
            def generate(self, prompt, temperature=0.5, max_tokens=2500):
                raise RuntimeError("LLM service unavailable")

        # Success branch
        strategy_success = ContentRefreshStrategy(llm_client=MockLLMSuccess())
        res_success = strategy_success.refresh_page_content(
            current_content="Old content 2024", focus_keyword="test", missing_lsi=["A"], target_year=2026
        )
        assert res_success == "Successfully refreshed by LLM in 2026."

        # Failure / exception fallback branch
        strategy_failure = ContentRefreshStrategy(llm_client=MockLLMFailure())
        res_failure = strategy_failure.refresh_page_content(
            current_content="Original untouched content", focus_keyword="test", missing_lsi=[], target_year=2026
        )
        assert res_failure == "Original untouched content"

    def test_audit_all_risk_tier_distribution(self):
        now = datetime.now(timezone.utc)
        pages = [
            # CRITICAL_EMERGENCY (score >= 0.70)
            PageDecayInput(
                url="https://example.com/crit",
                last_modified_iso=(now - timedelta(days=200)).isoformat(),
                current_30_clicks=10,
                baseline_90_clicks=900,
            ),
            # HIGH_DECAY (score between 0.50 and 0.69, elapsed < 60)
            PageDecayInput(
                url="https://example.com/high",
                last_modified_iso=(now - timedelta(days=20)).isoformat(),
                current_30_clicks=20,
                baseline_90_clicks=300,
            ),
            # MODERATE_DECAY (0.35 - 0.49)
            PageDecayInput(
                url="https://example.com/mod",
                last_modified_iso=(now - timedelta(days=40)).isoformat(),
                current_30_clicks=65,
                baseline_90_clicks=300,
            ),
            # FRESHNESS_AT_RISK (0.20 - 0.34 or age >= 180)
            PageDecayInput(
                url="https://example.com/fresh-risk",
                last_modified_iso=(now - timedelta(days=190)).isoformat(),
                current_30_clicks=95,
                baseline_90_clicks=300,
            ),
            # STABLE_EVERGREEN (< 0.20 and elapsed < 180)
            PageDecayInput(
                url="https://example.com/stable",
                last_modified_iso=(now - timedelta(days=10)).isoformat(),
                current_30_clicks=100,
                baseline_90_clicks=300,
            ),
        ]

        req = DecayAuditRequest(
            pages=pages,
            vertical=DecayIndustryVertical.TECH_AI,
            minimum_decay_threshold=0.0,
        )
        res = EnterpriseContentDecayEngine.audit_decay(req)
        assert res.total_pages_analyzed == 5
        assert res.critical_emergency_count >= 1
        assert res.high_decay_count >= 1
        assert res.moderate_decay_count >= 1
        assert res.freshness_at_risk_count >= 1
        assert res.stable_count >= 1

    def test_diff_moderate_polish_and_minor_tweak_branches(self):
        # Moderate Polish: change_density between 10% and 30% and word_change_pct < 25%
        orig = "\n".join([f"Line {i} content text" for i in range(10)])
        upd = "\n".join([f"Line {i} content text" if i != 2 else "Line 2 content updated text" for i in range(10)])
        res_polish = EnterpriseContentDecayEngine.compute_content_diff(
            ContentDiffRequest(original_content=orig, updated_content=upd)
        )
        assert "Moderate Polish" in res_polish.freshness_verdict

        # Minor Tweak: 40 lines, 1 altered line -> change_density < 10%
        orig_long = "\n".join([f"Line {i} content text with multiple words" for i in range(40)])
        upd_long = "\n".join([f"Line {i} content text with multiple words" if i != 0 else "Line 0 content altered with multiple words" for i in range(40)])
        res_minor = EnterpriseContentDecayEngine.compute_content_diff(
            ContentDiffRequest(original_content=orig_long, updated_content=upd_long)
        )
        assert "Minor Tweak" in res_minor.freshness_verdict


