"""Tests for TASK-103: Core Web Vitals RUM, INP & LoAF Diagnostic Engine.

Validates InpLoafEngine unit calculations, outlier dropping, subpart decompositions,
LoAF script correlations, and FastAPI endpoint routes via TestClient.
"""

from __future__ import annotations

import pytest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes.inp_loaf import router as inp_loaf_router
from src.api.inp_loaf_engine import InpLoafEngine
from src.api.schemas import (
    InpBottleneckSubpart,
    InpRating,
    InpSubpartTimings,
    LoafEntry,
    LoafInvokerType,
    LoafScriptAttribution,
    RumAuditRequest,
    RumInteractionSample,
    SingleInteractionAuditRequest,
)


@pytest.fixture
def client():
    """Create FastAPI TestClient for inp_loaf routes."""
    test_app = FastAPI()
    test_app.include_router(inp_loaf_router)
    return TestClient(test_app)


@pytest.fixture
def engine():
    """Instantiate InpLoafEngine."""
    return InpLoafEngine()


def make_sample(
    interaction_id: str,
    event_type: str,
    input_delay: float,
    proc_duration: float,
    pres_delay: float,
    selector: str = "#submit-btn",
    loaf_entries: list[LoafEntry] | None = None,
) -> RumInteractionSample:
    """Helper to construct a RumInteractionSample."""
    engine = InpLoafEngine()
    timings = engine.decompose_subparts(input_delay, proc_duration, pres_delay)
    return RumInteractionSample(
        interaction_id=interaction_id,
        event_type=event_type,
        target_element_selector=selector,
        timestamp_ms=1000.0,
        subpart_timings=timings,
        associated_loaf_entries=loaf_entries or [],
    )


# ==============================================================================
# Engine Unit Tests
# ==============================================================================

class TestInpLoafEngineUnit:
    """Unit tests for InpLoafEngine."""

    def test_classify_rating(self, engine: InpLoafEngine):
        assert engine.classify_rating(50.0) == InpRating.GOOD
        assert engine.classify_rating(200.0) == InpRating.GOOD
        assert engine.classify_rating(200.1) == InpRating.NEEDS_IMPROVEMENT
        assert engine.classify_rating(500.0) == InpRating.NEEDS_IMPROVEMENT
        assert engine.classify_rating(500.1) == InpRating.POOR
        assert engine.classify_rating(1200.0) == InpRating.POOR

    def test_decompose_subparts_zero(self, engine: InpLoafEngine):
        timings = engine.decompose_subparts(0.0, 0.0, 0.0)
        assert timings.total_duration_ms == 0.0
        assert timings.dominant_subpart == InpBottleneckSubpart.BALANCED

    def test_decompose_subparts_input_delay_dominant(self, engine: InpLoafEngine):
        timings = engine.decompose_subparts(150.0, 20.0, 30.0)
        assert timings.total_duration_ms == 200.0
        assert timings.dominant_subpart == InpBottleneckSubpart.INPUT_DELAY

    def test_decompose_subparts_processing_dominant(self, engine: InpLoafEngine):
        timings = engine.decompose_subparts(20.0, 160.0, 20.0)
        assert timings.total_duration_ms == 200.0
        assert timings.dominant_subpart == InpBottleneckSubpart.PROCESSING_DURATION

    def test_decompose_subparts_presentation_dominant(self, engine: InpLoafEngine):
        timings = engine.decompose_subparts(20.0, 30.0, 150.0)
        assert timings.total_duration_ms == 200.0
        assert timings.dominant_subpart == InpBottleneckSubpart.PRESENTATION_DELAY

    def test_decompose_subparts_balanced(self, engine: InpLoafEngine):
        timings = engine.decompose_subparts(35.0, 35.0, 30.0)
        assert timings.total_duration_ms == 100.0
        assert timings.dominant_subpart == InpBottleneckSubpart.BALANCED

    def test_decompose_subparts_negative_clamping(self, engine: InpLoafEngine):
        timings = engine.decompose_subparts(-10.0, 100.0, -5.0)
        assert timings.input_delay_ms == 0.0
        assert timings.processing_duration_ms == 100.0
        assert timings.presentation_delay_ms == 0.0
        assert timings.total_duration_ms == 100.0
        assert timings.dominant_subpart == InpBottleneckSubpart.PROCESSING_DURATION

    def test_calculate_percentile_empty_and_single(self, engine: InpLoafEngine):
        assert engine.calculate_percentile([], 75.0) == 0.0
        assert engine.calculate_percentile([125.0], 75.0) == 125.0

    def test_calculate_percentile_interpolation(self, engine: InpLoafEngine):
        values = [100.0, 200.0, 300.0, 400.0, 500.0]
        # p50 = 300.0, p75 = 400.0
        p50 = engine.calculate_percentile(values, 50.0)
        p75 = engine.calculate_percentile(values, 75.0)
        assert p50 == 300.0
        assert p75 == 400.0

    def test_is_third_party_script(self, engine: InpLoafEngine):
        assert engine.is_third_party_script("https://www.googletagmanager.com/gtm.js?id=GTM-123") is True
        assert engine.is_third_party_script("https://cdn.segment.com/analytics.js/v1/123") is True
        assert engine.is_third_party_script("https://example.com/assets/app.js") is False

    def test_calculate_session_inp_empty_raises(self, engine: InpLoafEngine):
        with pytest.raises(ValueError, match="has no interaction samples"):
            engine.calculate_session_inp("sess_empty", [])

    def test_calculate_session_inp_under_50_samples(self, engine: InpLoafEngine):
        samples = [
            make_sample("int_1", "click", 20.0, 30.0, 50.0),  # total 100
            make_sample("int_2", "keydown", 50.0, 100.0, 150.0),  # total 300
            make_sample("int_3", "pointerdown", 10.0, 10.0, 20.0),  # total 40
        ]
        summary = engine.calculate_session_inp("sess_1", samples)
        assert summary.session_id == "sess_1"
        assert summary.interaction_count == 3
        assert summary.session_inp_ms == 300.0
        assert summary.worst_interaction_id == "int_2"
        assert summary.worst_interaction_event == "keydown"
        assert summary.session_rating == InpRating.NEEDS_IMPROVEMENT

    def test_calculate_session_inp_over_50_samples_drops_outlier(self, engine: InpLoafEngine):
        # 55 samples: 1 outlier should be dropped (55 // 50 = 1).
        # Worst is 999ms, 2nd worst is 450ms. Session INP should be 450ms.
        samples = [
            make_sample("worst_outlier", "click", 400.0, 400.0, 199.0),  # 999ms
            make_sample("second_worst", "pointerdown", 150.0, 150.0, 150.0),  # 450ms
        ]
        for idx in range(53):
            samples.append(make_sample(f"norm_{idx}", "click", 10.0, 10.0, 10.0))  # 30ms

        assert len(samples) == 55
        summary = engine.calculate_session_inp("sess_high_volume", samples)
        assert summary.interaction_count == 55
        assert summary.session_inp_ms == 450.0
        assert summary.worst_interaction_id == "second_worst"
        assert summary.session_rating == InpRating.NEEDS_IMPROVEMENT

    def test_diagnose_single_interaction_input_delay_with_loaf(self, engine: InpLoafEngine):
        loaf = LoafEntry(
            frame_duration_ms=180.0,
            blocking_duration_ms=120.0,
            style_and_layout_duration_ms=15.0,
            render_start_delay_ms=20.0,
            scripts=[
                LoafScriptAttribution(
                    source_url="https://www.googletagmanager.com/gtag/js",
                    function_name="dispatchBeacon",
                    invoker_type=LoafInvokerType.EVENT_LISTENER,
                    execution_duration_ms=85.0,
                    is_third_party=True,
                )
            ],
        )
        sample = make_sample("int_inp_bottle", "click", 250.0, 30.0, 20.0, selector="button.checkout", loaf_entries=[loaf])
        req = SingleInteractionAuditRequest(interaction=sample)
        res = engine.diagnose_single_interaction(req)

        assert res.interaction_id == "int_inp_bottle"
        assert res.total_duration_ms == 300.0
        assert res.rating == InpRating.NEEDS_IMPROVEMENT
        assert res.dominant_subpart == InpBottleneckSubpart.INPUT_DELAY
        assert res.subpart_breakdown_percentages["input_delay_percentage"] > 80.0
        assert res.loaf_attribution_summary["total_loaf_entries"] == 1
        assert res.loaf_attribution_summary["total_blocking_duration_ms"] == 120.0
        assert len(res.immediate_remediations) >= 2
        assert any("googletagmanager" in rem for rem in res.immediate_remediations)

    def test_diagnose_single_interaction_processing_dominant(self, engine: InpLoafEngine):
        sample = make_sample("int_proc_bottle", "keydown", 20.0, 350.0, 30.0, selector="input#search")
        req = SingleInteractionAuditRequest(interaction=sample)
        res = engine.diagnose_single_interaction(req)

        assert res.dominant_subpart == InpBottleneckSubpart.PROCESSING_DURATION
        assert any("synchronous JavaScript" in rem for rem in res.immediate_remediations)
        assert any("Web Worker" in rem for rem in res.immediate_remediations)

    def test_diagnose_single_interaction_presentation_dominant_with_layout(self, engine: InpLoafEngine):
        loaf = LoafEntry(
            frame_duration_ms=220.0,
            blocking_duration_ms=90.0,
            style_and_layout_duration_ms=65.0,  # >30ms
            render_start_delay_ms=10.0,
            scripts=[],
        )
        sample = make_sample("int_pres_bottle", "pointerdown", 20.0, 30.0, 250.0, selector="div.carousel", loaf_entries=[loaf])
        req = SingleInteractionAuditRequest(interaction=sample)
        res = engine.diagnose_single_interaction(req)

        assert res.dominant_subpart == InpBottleneckSubpart.PRESENTATION_DELAY
        assert any("layout thrashing" in rem for rem in res.immediate_remediations)
        assert any("style and layout recalculation" in rem for rem in res.immediate_remediations)

    def test_diagnose_single_interaction_balanced(self, engine: InpLoafEngine):
        sample = make_sample("int_balanced", "click", 30.0, 35.0, 35.0, selector="a.nav-link")
        req = SingleInteractionAuditRequest(interaction=sample)
        res = engine.diagnose_single_interaction(req)

        assert res.dominant_subpart == InpBottleneckSubpart.BALANCED
        assert any("distributed evenly" in rem for rem in res.immediate_remediations)

    def test_audit_rum_corpus_empty_url_raises(self, engine: InpLoafEngine):
        req = RumAuditRequest(url="   ", interaction_samples=[make_sample("1", "click", 10, 10, 10)])
        with pytest.raises(ValueError, match="URL cannot be empty"):
            engine.audit_rum_corpus(req)

    def test_audit_rum_corpus_no_samples_raises(self, engine: InpLoafEngine):
        req = RumAuditRequest(url="https://example.com")
        with pytest.raises(ValueError, match="No valid interaction samples"):
            engine.audit_rum_corpus(req)

    def test_audit_rum_corpus_multi_sessions_comprehensive(self, engine: InpLoafEngine):
        loaf1 = LoafEntry(
            frame_duration_ms=160.0,
            blocking_duration_ms=90.0,
            style_and_layout_duration_ms=20.0,
            render_start_delay_ms=10.0,
            scripts=[
                LoafScriptAttribution(
                    source_url="https://connect.facebook.net/en_US/sdk.js",
                    function_name="trackPixel",
                    invoker_type=LoafInvokerType.EVENT_LISTENER,
                    execution_duration_ms=75.0,
                    is_third_party=True,
                )
            ],
        )
        session1 = [
            make_sample("s1_i1", "click", 180.0, 40.0, 30.0, selector="button#checkout", loaf_entries=[loaf1]),
            make_sample("s1_i2", "pointerdown", 20.0, 20.0, 20.0, selector="nav a"),
        ]
        session2 = [
            make_sample("s2_i1", "keydown", 300.0, 50.0, 50.0, selector="input#search"),
        ]
        session3 = [
            make_sample("s3_i1", "click", 50.0, 400.0, 150.0, selector="button#checkout"),
        ]

        req = RumAuditRequest(
            url="https://example.com/shop",
            device_type="mobile",
            session_samples=[session1, session2, session3],
        )
        res = engine.audit_rum_corpus(req)

        assert res.url == "https://example.com/shop"
        assert res.device_type == "mobile"
        assert res.inp_analysis.total_sessions_evaluated == 3
        assert res.inp_analysis.total_interactions_evaluated == 4
        assert res.inp_analysis.p75_inp_ms > 200.0
        assert res.overall_rating in (InpRating.NEEDS_IMPROVEMENT, InpRating.POOR)
        assert len(res.inp_analysis.worst_offending_element_selectors) >= 1
        assert res.inp_analysis.worst_offending_element_selectors[0]["selector"] in ("button#checkout", "input#search")
        assert len(res.inp_analysis.top_culprit_scripts) >= 1
        assert "connect.facebook.net" in res.inp_analysis.top_culprit_scripts[0]["source_url"]
        assert res.inp_analysis.loaf_blocking_ratio > 0.0
        assert len(res.actionable_remediations) >= 3
        assert res.rum_data_sufficiency is False  # 3 sessions < 10

    def test_audit_rum_corpus_flat_interaction_samples_fallback(self, engine: InpLoafEngine):
        samples = [
            make_sample("flat_1", "click", 30.0, 20.0, 20.0),
            make_sample("flat_2", "click", 40.0, 30.0, 20.0),
        ]
        req = RumAuditRequest(
            url="https://example.com/blog",
            interaction_samples=samples,
        )
        res = engine.audit_rum_corpus(req)

        assert res.inp_analysis.total_sessions_evaluated == 1
        assert res.inp_analysis.total_interactions_evaluated == 2
        assert res.overall_rating == InpRating.GOOD
        assert res.inp_analysis.good_percentage == 100.0

    def test_get_catalog(self, engine: InpLoafEngine):
        catalog = engine.get_catalog()
        assert catalog.crux_inp_thresholds["thresholds_ms"]["good"] == "<= 200"
        assert catalog.subpart_target_budgets["input_delay_ms"]["target"] == "<= 50"
        assert "scheduler_yield_pattern" in catalog.remediation_code_patterns
        assert "debounced_input_listener" in catalog.remediation_code_patterns
        assert "web_worker_offload" in catalog.remediation_code_patterns
        assert len(catalog.best_practices) >= 4


# ==============================================================================
# FastAPI Routes Integration Tests
# ==============================================================================

class TestInpLoafRoutesIntegration:
    """Integration tests for INP & LoAF FastAPI routes."""

    def test_audit_endpoint_success(self, client: TestClient):
        payload = {
            "url": "https://example.com",
            "device_type": "desktop",
            "session_samples": [
                [
                    {
                        "interaction_id": "int_route_1",
                        "event_type": "click",
                        "target_element_selector": "button#cta",
                        "timestamp_ms": 1200.0,
                        "subpart_timings": {
                            "input_delay_ms": 30.0,
                            "processing_duration_ms": 40.0,
                            "presentation_delay_ms": 30.0,
                            "total_duration_ms": 100.0,
                            "dominant_subpart": "processing_duration",
                        },
                        "associated_loaf_entries": [],
                    }
                ]
            ],
        }
        resp = client.post("/api/v1/inp-loaf/audit", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["url"] == "https://example.com"
        assert data["overall_rating"] == "good"
        assert data["inp_analysis"]["p75_inp_ms"] == 100.0
        assert len(data["actionable_remediations"]) > 0

    def test_audit_endpoint_empty_url_400(self, client: TestClient):
        payload = {
            "url": "   ",
            "session_samples": [
                [
                    {
                        "interaction_id": "int_1",
                        "event_type": "click",
                        "subpart_timings": {
                            "input_delay_ms": 10.0,
                            "processing_duration_ms": 10.0,
                            "presentation_delay_ms": 10.0,
                            "total_duration_ms": 30.0,
                            "dominant_subpart": "balanced",
                        },
                    }
                ]
            ],
        }
        resp = client.post("/api/v1/inp-loaf/audit", json=payload)
        assert resp.status_code == 400
        assert "cannot be empty" in resp.json()["detail"]

    def test_audit_endpoint_no_samples_400(self, client: TestClient):
        payload = {
            "url": "https://example.com",
            "session_samples": [],
            "interaction_samples": [],
        }
        resp = client.post("/api/v1/inp-loaf/audit", json=payload)
        assert resp.status_code == 400
        assert "No interaction samples" in resp.json()["detail"]

    def test_audit_endpoint_invalid_schema_422(self, client: TestClient):
        payload = {
            "url": "https://example.com",
            "session_samples": "invalid_format_string_not_list",
        }
        resp = client.post("/api/v1/inp-loaf/audit", json=payload)
        assert resp.status_code == 422

    def test_audit_endpoint_internal_error_500(self, client: TestClient):
        with patch.object(InpLoafEngine, "audit_rum_corpus", side_effect=RuntimeError("Engine crash")):
            payload = {
                "url": "https://example.com",
                "interaction_samples": [
                    {
                        "interaction_id": "int_1",
                        "event_type": "click",
                        "subpart_timings": {
                            "input_delay_ms": 10.0,
                            "processing_duration_ms": 10.0,
                            "presentation_delay_ms": 10.0,
                            "total_duration_ms": 30.0,
                            "dominant_subpart": "balanced",
                        },
                    }
                ],
            }
            resp = client.post("/api/v1/inp-loaf/audit", json=payload)
            assert resp.status_code == 500
            assert "Failed to execute RUM INP audit" in resp.json()["detail"]

    def test_interaction_endpoint_success(self, client: TestClient):
        payload = {
            "interaction": {
                "interaction_id": "int_single_1",
                "event_type": "pointerdown",
                "target_element_selector": "div.menu-toggle",
                "timestamp_ms": 500.0,
                "subpart_timings": {
                    "input_delay_ms": 150.0,
                    "processing_duration_ms": 20.0,
                    "presentation_delay_ms": 30.0,
                    "total_duration_ms": 200.0,
                    "dominant_subpart": "input_delay",
                },
                "associated_loaf_entries": [
                    {
                        "frame_duration_ms": 190.0,
                        "blocking_duration_ms": 110.0,
                        "style_and_layout_duration_ms": 12.0,
                        "render_start_delay_ms": 8.0,
                        "scripts": [
                            {
                                "source_url": "https://cdn.segment.com/analytics.js",
                                "function_name": "track",
                                "invoker_type": "event-listener",
                                "execution_duration_ms": 65.0,
                                "is_third_party": True,
                            }
                        ],
                    }
                ],
            }
        }
        resp = client.post("/api/v1/inp-loaf/interaction", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["interaction_id"] == "int_single_1"
        assert data["rating"] == "good"
        assert data["dominant_subpart"] == "input_delay"
        assert data["loaf_attribution_summary"]["total_loaf_entries"] == 1
        assert len(data["immediate_remediations"]) >= 1

    def test_interaction_endpoint_empty_id_400(self, client: TestClient):
        payload = {
            "interaction": {
                "interaction_id": "   ",
                "event_type": "click",
                "subpart_timings": {
                    "input_delay_ms": 10.0,
                    "processing_duration_ms": 10.0,
                    "presentation_delay_ms": 10.0,
                    "total_duration_ms": 30.0,
                    "dominant_subpart": "balanced",
                },
            }
        }
        resp = client.post("/api/v1/inp-loaf/interaction", json=payload)
        assert resp.status_code == 400
        assert "cannot be empty" in resp.json()["detail"]

    def test_interaction_endpoint_invalid_schema_422(self, client: TestClient):
        payload = {"interaction": "not_an_object"}
        resp = client.post("/api/v1/inp-loaf/interaction", json=payload)
        assert resp.status_code == 422

    def test_interaction_endpoint_internal_error_500(self, client: TestClient):
        with patch.object(InpLoafEngine, "diagnose_single_interaction", side_effect=RuntimeError("Diag crash")):
            payload = {
                "interaction": {
                    "interaction_id": "int_err",
                    "event_type": "click",
                    "subpart_timings": {
                        "input_delay_ms": 10.0,
                        "processing_duration_ms": 10.0,
                        "presentation_delay_ms": 10.0,
                        "total_duration_ms": 30.0,
                        "dominant_subpart": "balanced",
                    },
                }
            }
            resp = client.post("/api/v1/inp-loaf/interaction", json=payload)
            assert resp.status_code == 500
            assert "Failed to diagnose interaction" in resp.json()["detail"]

    def test_standards_endpoint_success(self, client: TestClient):
        resp = client.get("/api/v1/inp-loaf/standards")
        assert resp.status_code == 200
        data = resp.json()
        assert "crux_inp_thresholds" in data
        assert "subpart_target_budgets" in data
        assert "loaf_spec_parameters" in data
        assert "remediation_code_patterns" in data
        assert len(data["best_practices"]) >= 4

    def test_standards_endpoint_internal_error_500(self, client: TestClient):
        with patch.object(InpLoafEngine, "get_catalog", side_effect=RuntimeError("Catalog crash")):
            resp = client.get("/api/v1/inp-loaf/standards")
            assert resp.status_code == 500
            assert "Failed to retrieve standards catalog" in resp.json()["detail"]
