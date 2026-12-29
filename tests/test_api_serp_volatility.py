"""Tests for Real-Time SERP Volatility, Algorithm Fluctuation & Rank Anomaly Engine (TASK-092)."""

from unittest.mock import patch
from fastapi.testclient import TestClient
import pytest

from src.api.app import app
from src.api.schemas import (
    AnomalyAttribution,
    KeywordRankSnapshot,
    RankChangeType,
    SerpVolatilityAnalyzeRequest,
    VolatilitySeverity,
)
from src.api.serp_volatility_engine import SerpVolatilityEngine

client = TestClient(app)


class TestSerpVolatilityEngineUnit:
    """Unit tests for mathematical SERP volatility modeling and anomaly detection."""

    def test_compute_delta(self):
        """Should calculate correct numeric position deltas."""
        # Both present
        assert SerpVolatilityEngine.compute_delta(10, 3) == 7   # Improved from 10 to 3
        assert SerpVolatilityEngine.compute_delta(3, 10) == -7  # Declined from 3 to 10
        assert SerpVolatilityEngine.compute_delta(5, 5) == 0    # Stable

        # New entrant
        assert SerpVolatilityEngine.compute_delta(None, 15) == 86
        assert SerpVolatilityEngine.compute_delta(None, 100) == 1

        # Lost from top 100
        assert SerpVolatilityEngine.compute_delta(20, None) == -81
        assert SerpVolatilityEngine.compute_delta(100, None) == -1

        # Both None
        assert SerpVolatilityEngine.compute_delta(None, None) == 0

    def test_classify_movement_types(self):
        """Should accurately classify movement into qualitative categories."""
        # AI Displaced
        snap_ai = KeywordRankSnapshot(keyword="seo guide", url="https://example.com/guide", previous_rank=3, current_rank=5, ai_overview_displaced=True)
        assert SerpVolatilityEngine.classify_movement(snap_ai, delta=-2) == RankChangeType.AI_DISPLACED

        # New entrant
        snap_new = KeywordRankSnapshot(keyword="schema tool", url="https://example.com/schema", previous_rank=None, current_rank=12)
        assert SerpVolatilityEngine.classify_movement(snap_new, delta=89) == RankChangeType.NEW_ENTRANT

        # Lost from top 100
        snap_lost = KeywordRankSnapshot(keyword="hreflang tool", url="https://example.com/hreflang", previous_rank=18, current_rank=None)
        assert SerpVolatilityEngine.classify_movement(snap_lost, delta=-83) == RankChangeType.LOST_FROM_TOP_100

        # Improved (>= 3)
        snap_imp = KeywordRankSnapshot(keyword="cwv audit", url="https://example.com/cwv", previous_rank=14, current_rank=9)
        assert SerpVolatilityEngine.classify_movement(snap_imp, delta=5) == RankChangeType.IMPROVED

        # Declined (<= -3)
        snap_dec = KeywordRankSnapshot(keyword="crawler logs", url="https://example.com/logs", previous_rank=4, current_rank=11)
        assert SerpVolatilityEngine.classify_movement(snap_dec, delta=-7) == RankChangeType.DECLINED

        # Stable (-2 to +2)
        snap_stb = KeywordRankSnapshot(keyword="eeat score", url="https://example.com/eeat", previous_rank=7, current_rank=8)
        assert SerpVolatilityEngine.classify_movement(snap_stb, delta=-1) == RankChangeType.STABLE

    def test_calculate_volatility_score_empty(self):
        """Should return 0.0 and CALM for empty lists."""
        score, severity = SerpVolatilityEngine.calculate_volatility_score([], [])
        assert score == 0.0
        assert severity == VolatilitySeverity.CALM

    def test_calculate_volatility_score_tiers(self):
        """Should correctly assign Calm, Moderate, High, and Stormy bands."""
        # Calm: 10 stable keywords
        calm_snaps = [
            KeywordRankSnapshot(keyword=f"k{i}", url=f"https://ex.com/{i}", previous_rank=i+1, current_rank=i+1)
            for i in range(10)
        ]
        calm_deltas = [0] * 10
        score, severity = SerpVolatilityEngine.calculate_volatility_score(calm_snaps, calm_deltas)
        assert score < 3.0
        assert severity == VolatilitySeverity.CALM

        # Moderate: slight movements
        mod_snaps = [
            KeywordRankSnapshot(keyword=f"k{i}", url=f"https://ex.com/{i}", previous_rank=10, current_rank=10 + (2 if i % 2 == 0 else -2))
            for i in range(10)
        ]
        mod_deltas = [2 if i % 2 == 0 else -2 for i in range(10)]
        score_mod, sev_mod = SerpVolatilityEngine.calculate_volatility_score(mod_snaps, mod_deltas)
        assert sev_mod in [VolatilitySeverity.CALM, VolatilitySeverity.MODERATE]

        # High: large swings
        high_snaps = [
            KeywordRankSnapshot(keyword=f"k{i}", url=f"https://ex.com/{i}", previous_rank=20, current_rank=20 + (8 if i % 2 == 0 else -8))
            for i in range(10)
        ]
        high_deltas = [8 if i % 2 == 0 else -8 for i in range(10)]
        score_high, sev_high = SerpVolatilityEngine.calculate_volatility_score(high_snaps, high_deltas)
        assert sev_high in [VolatilitySeverity.HIGH, VolatilitySeverity.STORMY]

        # Stormy: extreme upheaval with severe drops and AI displacement
        stormy_snaps = [
            KeywordRankSnapshot(keyword=f"k{i}", url=f"https://ex.com/{i}", previous_rank=5, current_rank=35, ai_overview_displaced=True, ai_overview_present=True)
            for i in range(10)
        ]
        stormy_deltas = [-30] * 10
        score_stormy, sev_stormy = SerpVolatilityEngine.calculate_volatility_score(stormy_snaps, stormy_deltas)
        assert score_stormy >= 8.0
        assert sev_stormy == VolatilitySeverity.STORMY

    def test_attribute_macro_cause_variations(self):
        """Should detect site-wide technical drop, SERP layout mutation, and algorithmic update."""
        # 1. Technical drop: overwhelmingly negative across all URLs
        snaps = [
            KeywordRankSnapshot(keyword=f"k{i}", url=f"https://ex.com/{i}", previous_rank=5, current_rank=30)
            for i in range(6)
        ]
        cause_tech = SerpVolatilityEngine.attribute_macro_cause(
            snapshots=snaps,
            deltas=[-25] * 6,
            improved=0,
            declined=6,
            lost=0,
            ai_displaced=0,
        )
        assert cause_tech == AnomalyAttribution.SITE_WIDE_TECHNICAL_DROP

        # 2. SERP Layout: dominated by AI overview displacement
        cause_layout = SerpVolatilityEngine.attribute_macro_cause(
            snapshots=snaps,
            deltas=[-3] * 6,
            improved=0,
            declined=6,
            lost=0,
            ai_displaced=5,
        )
        assert cause_layout == AnomalyAttribution.SERP_LAYOUT_MUTATION

        # 3. Macro Algorithmic Update: both winners and losers
        cause_algo = SerpVolatilityEngine.attribute_macro_cause(
            snapshots=snaps,
            deltas=[5, -6, 7, -8, 4, -5],
            improved=3,
            declined=3,
            lost=0,
            ai_displaced=0,
        )
        assert cause_algo == AnomalyAttribution.MACRO_ALGORITHMIC_UPDATE

        # 4. Isolated / Empty
        assert SerpVolatilityEngine.attribute_macro_cause([], [], 0, 0, 0, 0) == AnomalyAttribution.ISOLATED_PAGE_REGRESSION

    def test_detect_anomalies(self):
        """Should isolate anomalies for severe drops, AI displacement, drops off top 100, and positive surges."""
        snaps = [
            KeywordRankSnapshot(keyword="normal1", url="https://ex.com/1", previous_rank=10, current_rank=10),
            KeywordRankSnapshot(keyword="normal2", url="https://ex.com/2", previous_rank=10, current_rank=11),
            KeywordRankSnapshot(keyword="normal3", url="https://ex.com/3", previous_rank=10, current_rank=9),
            KeywordRankSnapshot(keyword="ai_term", url="https://ex.com/ai", previous_rank=3, current_rank=7, ai_overview_displaced=True),
            KeywordRankSnapshot(keyword="lost_term", url="https://ex.com/lost", previous_rank=15, current_rank=None),
            KeywordRankSnapshot(keyword="severe_drop", url="https://ex.com/drop", previous_rank=5, current_rank=28),
            KeywordRankSnapshot(keyword="surge_term", url="https://ex.com/surge", previous_rank=30, current_rank=5),
        ]
        deltas = [
            0,
            -1,
            1,
            -4,
            -86,
            -23,
            25,
        ]

        anomalies = SerpVolatilityEngine.detect_anomalies(
            snapshots=snaps,
            deltas=deltas,
            z_threshold=1.5,
            macro_cause=AnomalyAttribution.MACRO_ALGORITHMIC_UPDATE,
        )

        flagged_keywords = [a.keyword for a in anomalies]
        assert "ai_term" in flagged_keywords
        assert "lost_term" in flagged_keywords
        assert "severe_drop" in flagged_keywords
        assert "surge_term" in flagged_keywords
        assert "normal1" not in flagged_keywords

    def test_compute_distribution(self):
        """Should classify deltas into correct distribution buckets."""
        deltas = [15, 6, 2, 0, -2, -7, -18]
        dist = SerpVolatilityEngine.compute_distribution(deltas)
        assert dist["+10+"] == 1
        assert dist["+4 to +9"] == 1
        assert dist["+1 to +3"] == 1
        assert dist["stable (0)"] == 1
        assert dist["-1 to -3"] == 1
        assert dist["-4 to -9"] == 1
        assert dist["-10+"] == 1

    def test_generate_recommendations(self):
        """Should output context-specific recommendations."""
        # Stormy with technical drop
        recs = SerpVolatilityEngine.generate_recommendations(
            volatility_score=9.2,
            severity=VolatilitySeverity.STORMY,
            macro_cause=AnomalyAttribution.SITE_WIDE_TECHNICAL_DROP,
            anomalies=[],
            ai_displaced_count=2,
        )
        recs_text = " ".join(recs)
        assert "CRITICAL" in recs_text
        assert "URGENT TECHNICAL AUDIT" in recs_text
        assert "AI OVERVIEW DEFENSE" in recs_text

        # High with algorithmic update
        recs_algo = SerpVolatilityEngine.generate_recommendations(
            volatility_score=6.5,
            severity=VolatilitySeverity.HIGH,
            macro_cause=AnomalyAttribution.MACRO_ALGORITHMIC_UPDATE,
            anomalies=[],
            ai_displaced_count=0,
        )
        recs_algo_text = " ".join(recs_algo)
        assert "HIGH VOLATILITY" in recs_algo_text
        assert "ALGORITHM UPDATE RECOVERY" in recs_algo_text

        # Calm equilibrium
        recs_calm = SerpVolatilityEngine.generate_recommendations(
            volatility_score=1.2,
            severity=VolatilitySeverity.CALM,
            macro_cause=AnomalyAttribution.ISOLATED_PAGE_REGRESSION,
            anomalies=[],
            ai_displaced_count=0,
        )
        assert "ORGANIC SERP EQUILIBRIUM" in recs_calm[0]

    def test_get_thresholds(self):
        """Should return reference severity bands and criteria."""
        thresholds = SerpVolatilityEngine.get_thresholds()
        assert "calm" in thresholds.severity_bands
        assert "stormy" in thresholds.severity_bands
        assert "improved" in thresholds.change_classification_rules
        assert "site_wide_technical_drop" in thresholds.attribution_criteria


class TestSerpVolatilityApiIntegration:
    """Integration tests for FastAPI /api/v1/serp-volatility endpoints."""

    def test_analyze_route_success(self):
        """POST /api/v1/serp-volatility/analyze should return 200 OK with full report."""
        payload = {
            "domain": "example.com",
            "snapshots": [
                {
                    "keyword": "best seo tool",
                    "url": "https://example.com/tool",
                    "previous_rank": 5,
                    "current_rank": 3,
                },
                {
                    "keyword": "technical seo guide",
                    "url": "https://example.com/guide",
                    "previous_rank": 8,
                    "current_rank": 14,
                },
                {
                    "keyword": "crawl budget optimization",
                    "url": "https://example.com/crawl",
                    "previous_rank": 4,
                    "current_rank": 6,
                    "ai_overview_displaced": True,
                },
            ],
            "include_serp_features": True,
            "z_score_threshold": 2.0,
        }
        response = client.post("/api/v1/serp-volatility/analyze", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["total_keywords_tracked"] == 3
        assert "volatility_score" in data
        assert "severity" in data
        assert data["ai_displaced_count"] == 1
        assert len(data["recommendations"]) > 0

    def test_analyze_route_empty_domain(self):
        """POST /api/v1/serp-volatility/analyze should reject empty domain with 400."""
        payload = {
            "domain": "   ",
            "snapshots": [
                {"keyword": "k1", "url": "https://ex.com/1", "previous_rank": 1, "current_rank": 1}
            ],
        }
        response = client.post("/api/v1/serp-volatility/analyze", json=payload)
        assert response.status_code == 400
        assert "Domain must not be empty" in response.json()["detail"]

    def test_analyze_route_empty_snapshots(self):
        """POST /api/v1/serp-volatility/analyze should reject empty snapshots with 422/400."""
        payload = {"domain": "example.com", "snapshots": []}
        response = client.post("/api/v1/serp-volatility/analyze", json=payload)
        assert response.status_code in [400, 422]

    def test_thresholds_route_success(self):
        """GET /api/v1/serp-volatility/thresholds should return 200 OK with reference metadata."""
        response = client.get("/api/v1/serp-volatility/thresholds")
        assert response.status_code == 200
        data = response.json()
        assert "severity_bands" in data
        assert "calm" in data["severity_bands"]

    def test_analyze_route_value_error_handling(self):
        """POST /api/v1/serp-volatility/analyze should handle ValueError with 400."""
        with patch.object(SerpVolatilityEngine, "analyze", side_effect=ValueError("Invalid snapshot data")):
            payload = {
                "domain": "example.com",
                "snapshots": [{"keyword": "k", "url": "https://ex.com", "previous_rank": 1, "current_rank": 1}],
            }
            response = client.post("/api/v1/serp-volatility/analyze", json=payload)
            assert response.status_code == 400
            assert "Invalid snapshot data" in response.json()["detail"]

    def test_analyze_route_error_handling(self):
        """POST /api/v1/serp-volatility/analyze should handle unexpected exceptions with 500."""
        with patch.object(SerpVolatilityEngine, "analyze", side_effect=Exception("Database failure")):
            payload = {
                "domain": "example.com",
                "snapshots": [{"keyword": "k", "url": "https://ex.com", "previous_rank": 1, "current_rank": 1}],
            }
            response = client.post("/api/v1/serp-volatility/analyze", json=payload)
            assert response.status_code == 500
            assert "Failed to analyze SERP volatility" in response.json()["detail"]

    def test_thresholds_route_error_handling(self):
        """GET /api/v1/serp-volatility/thresholds should handle unexpected exceptions with 500."""
        with patch.object(SerpVolatilityEngine, "get_thresholds", side_effect=Exception("Config parse failure")):
            response = client.get("/api/v1/serp-volatility/thresholds")
            assert response.status_code == 500
            assert "Failed to fetch volatility thresholds" in response.json()["detail"]
