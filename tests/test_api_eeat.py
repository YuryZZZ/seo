"""
Unit and REST Integration Test Suite for E-E-A-T & Brand Authority Evaluation Engine (TASK-086).
"""

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.api.eeat_engine import EEATEngine
from src.api.schemas import (
    AuthorAuditRequest,
    AuthorAuditResponse,
    EEATBenchmarkResponse,
    EEATContentInput,
    EEATEvaluationResponse,
    EEATPillarStatus,
    YMYLLevel,
)

client = TestClient(app)


# ===========================================================================
# 1. Unit Tests: YMYL Classification & Dynamic Weights
# ===========================================================================

def test_classify_ymyl_health_finance_legal_and_none():
    # Health critical/high
    health_text = (
        "The patient presented with cardiac symptoms and required immediate diagnosis and clinical treatment. "
        "The physician prescribed targeted medication with specific dosage guidelines for oncology patients."
    )
    level, kws = EEATEngine.classify_ymyl(health_text, category_hint="health")
    assert level in (YMYLLevel.HIGH, YMYLLevel.CRITICAL)
    assert "diagnosis" in kws
    assert "treatment" in kws

    # Finance
    finance_text = (
        "Evaluating your investment portfolio, retirement 401k plans, mortgage interest rate fluctuations, "
        "and cryptocurrency holdings requires a licensed financial advisor."
    )
    level_fin, kws_fin = EEATEngine.classify_ymyl(finance_text)
    assert level_fin in (YMYLLevel.HIGH, YMYLLevel.CRITICAL)
    assert "investment" in kws_fin
    assert "portfolio" in kws_fin

    # None
    general_text = "Here is a complete guide to making homemade sourdough bread with flour and water."
    level_none, kws_none = EEATEngine.classify_ymyl(general_text)
    assert level_none == YMYLLevel.NONE
    assert len(kws_none) == 0


def test_get_weights_for_ymyl():
    weights_none = EEATEngine.get_weights_for_ymyl(YMYLLevel.NONE)
    assert sum(weights_none.values()) == pytest.approx(1.0)
    assert weights_none["experience"] == 0.25

    weights_crit = EEATEngine.get_weights_for_ymyl(YMYLLevel.CRITICAL)
    assert sum(weights_crit.values()) == pytest.approx(1.0)
    assert weights_crit["expertise"] == 0.40
    assert weights_crit["experience"] == 0.05


# ===========================================================================
# 2. Unit Tests: Pillar Evaluations
# ===========================================================================

def test_evaluate_experience_strong_and_weak():
    strong_input = EEATContentInput(
        content_text=(
            "In our testing of the flagship model, our team tested battery life over 48 hours. "
            "We evaluated cooling performance on our test bench and noticed a 25% decrease in thermal throttling. "
            "During our evaluation, we measured 120 fps consistently."
        )
    )
    p_exp = EEATEngine.evaluate_experience(strong_input, YMYLLevel.NONE)
    assert p_exp.score >= 70.0
    assert p_exp.status in (EEATPillarStatus.ADEQUATE, EEATPillarStatus.EXCELLENT)
    assert len(p_exp.strengths) >= 2

    weak_input = EEATContentInput(
        content_text="Smartphones are handheld mobile devices that allow individuals to communicate and access applications."
    )
    p_exp_weak = EEATEngine.evaluate_experience(weak_input, YMYLLevel.NONE)
    assert p_exp_weak.score <= 40.0
    assert any("firsthand" in g.lower() for g in p_exp_weak.gaps)


def test_evaluate_expertise_credentials_and_editorial():
    strong_input = EEATContentInput(
        content_text="This protocol was medically reviewed by Dr. Sarah Connor. The dosage must be calculated precisely.",
        author_name="Dr. Sarah Connor",
        author_bio="Dr. Sarah Connor, MD, PhD, is a board-certified neurologist with over 20 years of clinical research experience at academic medical centers.",
        author_credentials=["MD", "PhD"],
        has_editorial_policy=True,
    )
    p_expert = EEATEngine.evaluate_expertise(strong_input, YMYLLevel.HIGH)
    assert p_expert.score >= 80.0
    assert p_expert.status == EEATPillarStatus.EXCELLENT
    assert any("credentials" in s.lower() for s in p_expert.strengths)

    weak_input = EEATContentInput(
        content_text="Take two pills every morning to feel better immediately.",
        author_name="Anonymous Blogger",
        author_bio="",
        author_credentials=[],
        has_editorial_policy=False,
    )
    p_expert_weak = EEATEngine.evaluate_expertise(weak_input, YMYLLevel.HIGH)
    assert p_expert_weak.score <= 35.0
    assert any("credentials" in g.lower() for g in p_expert_weak.gaps)


def test_evaluate_authoritativeness_citations_and_profiles():
    strong_input = EEATContentInput(
        content_text="Extensive clinical trials on mRNA efficacy have shown robust immunogenicity across diverse populations.",
        outbound_links=[
            "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC1234567/",
            "https://www.cdc.gov/vaccines/covid-19/info-by-product/",
            "https://www.nature.com/articles/s41586-021-03744-4",
            "https://harvard.edu/research/immunology",
        ],
        author_same_as=[
            "https://scholar.google.com/citations?user=xyz123",
            "https://orcid.org/0000-0002-1825-0097",
            "https://www.linkedin.com/in/sarah-connor-md",
        ],
    )
    p_auth = EEATEngine.evaluate_authoritativeness(strong_input, YMYLLevel.HIGH)
    assert p_auth.score >= 80.0
    assert p_auth.status == EEATPillarStatus.EXCELLENT
    assert any("authoritative" in s.lower() for s in p_auth.strengths)

    weak_input = EEATContentInput(
        content_text="A lot of people say this works very well.",
        outbound_links=[],
        author_same_as=[],
    )
    p_auth_weak = EEATEngine.evaluate_authoritativeness(weak_input, YMYLLevel.NONE)
    assert p_auth_weak.score <= 30.0
    assert any("citations" in g.lower() for g in p_auth_weak.gaps)


def test_evaluate_trustworthiness_and_affiliate_disclosure():
    # Commercial with transparent disclosure
    commercial_clean = EEATContentInput(
        content_text="Check the current best price on Amazon. We may earn an affiliate commission when you buy now.",
        author_name="Jane Doe",
        has_contact_page=True,
        has_privacy_policy=True,
        has_editorial_policy=True,
        has_affiliate_disclosure=True,
        published_date="2026-01-15",
    )
    p_trust = EEATEngine.evaluate_trustworthiness(commercial_clean, YMYLLevel.LOW)
    assert p_trust.score >= 80.0
    assert p_trust.status == EEATPillarStatus.EXCELLENT

    # Commercial WITHOUT disclosure
    commercial_undisclosed = EEATContentInput(
        content_text="Buy now to get a 50% discount and the best price on Amazon.",
        author_name=None,
        has_contact_page=False,
        has_privacy_policy=False,
        has_editorial_policy=False,
        has_affiliate_disclosure=False,
    )
    p_trust_bad = EEATEngine.evaluate_trustworthiness(commercial_undisclosed, YMYLLevel.LOW)
    assert p_trust_bad.score < 25.0
    assert any("commercial" in g.lower() for g in p_trust_bad.gaps)


# ===========================================================================
# 3. Unit Tests: End-to-End Evaluation & Author Audit
# ===========================================================================

def test_evaluate_content_high_quality():
    input_data = EEATContentInput(
        url="https://health.example.com/cardiology/heart-health",
        title="Evidence-Based Cardiology: Prevention and Clinical Treatment Strategies",
        content_text=(
            "In our testing and clinical observational trials over 12 months, we evaluated 250 patients. "
            "We measured a 15% reduction in systolic blood pressure. "
            "This protocol was medically reviewed by Dr. Emily Vance, MD. "
            "Standard clinical medication dosage guidelines must be followed."
        ),
        author_name="Dr. Emily Vance",
        author_bio="Dr. Emily Vance, MD, FACC, is a practicing cardiologist and clinical researcher.",
        author_credentials=["MD", "FACC"],
        author_same_as=[
            "https://scholar.google.com/citations?user=123",
            "https://orcid.org/0000-0001-2345-6789",
        ],
        outbound_links=[
            "https://www.nih.gov/news-events/news-releases/heart-study",
            "https://www.cdc.gov/heartdisease/facts.htm",
        ],
        has_editorial_policy=True,
        has_contact_page=True,
        has_privacy_policy=True,
        has_affiliate_disclosure=False,
        published_date="2026-03-01",
        category_hint="health",
    )
    response = EEATEngine.evaluate_content(input_data)
    assert isinstance(response, EEATEvaluationResponse)
    assert response.overall_score >= 70.0
    assert response.ymyl_level in (YMYLLevel.HIGH, YMYLLevel.CRITICAL)
    assert len(response.pillars) == 4
    assert response.suggested_author_schema["name"] == "Dr. Emily Vance"
    assert response.suggested_author_schema["@type"] == "Person"


def test_evaluate_content_low_quality_anonymous():
    input_data = EEATContentInput(
        content_text="Invest in this crypto token now. You will make guaranteed 100x returns without risk.",
        author_name=None,
        has_contact_page=False,
        has_privacy_policy=False,
        category_hint="finance",
    )
    response = EEATEngine.evaluate_content(input_data)
    assert response.overall_score < 40.0
    assert any("unattributed" in issue.lower() for issue in response.critical_issues)


def test_audit_author_academic_and_basic():
    academic_req = AuthorAuditRequest(
        author_name="Prof. Alexander Wright",
        bio="Professor of Computer Science and Artificial Intelligence with 15 years in deep learning architectures.",
        credentials=["PhD", "PE"],
        same_as_links=[
            "https://scholar.google.com/citations?user=test",
            "https://orcid.org/0000-0003-9999-8888",
            "https://www.linkedin.com/in/prof-wright",
        ],
        publications_count=12,
    )
    res_academic = EEATEngine.audit_author(academic_req)
    assert isinstance(res_academic, AuthorAuditResponse)
    assert res_academic.authority_score >= 80.0
    assert res_academic.credential_level == "ACADEMIC_AUTHORITATIVE"
    assert "Google Scholar" in res_academic.verified_same_as_platforms
    assert "LinkedIn" in res_academic.verified_same_as_platforms
    assert res_academic.json_ld_schema["name"] == "Prof. Alexander Wright"

    basic_req = AuthorAuditRequest(
        author_name="John Doe",
        bio=None,
        credentials=[],
        same_as_links=[],
        publications_count=0,
    )
    res_basic = EEATEngine.audit_author(basic_req)
    assert res_basic.authority_score <= 35.0
    assert res_basic.credential_level == "NONE"
    assert len(res_basic.missing_signals) >= 3


def test_get_benchmarks():
    benchmarks = EEATEngine.get_benchmarks()
    assert isinstance(benchmarks, EEATBenchmarkResponse)
    assert "Health & Medical" in benchmarks.industry_benchmarks
    assert "critical" in benchmarks.weights_by_ymyl
    assert "Experience" in benchmarks.evaluation_rubric


# ===========================================================================
# 4. REST Endpoints Integration Tests
# ===========================================================================

def test_route_evaluate_eeat_success():
    payload = {
        "url": "https://example.com/gadgets/review-2026",
        "title": "Hands-on Benchmark: Best Ultrabooks of 2026",
        "content_text": (
            "In our testing across 30 days, we evaluated six flagship laptops on our test bench. "
            "We measured battery life and thermal throttling under intensive workloads. "
            "We found that Model X outperformed competitors by 18% in multi-threaded benchmarks."
        ),
        "author_name": "Marcus Kane",
        "author_bio": "Marcus Kane is a veteran hardware analyst with 12 years testing mobile computing silicon.",
        "author_credentials": ["BS", "PMP"],
        "author_same_as": ["https://www.linkedin.com/in/marcus-kane"],
        "outbound_links": ["https://statista.com/hardware-trends"],
        "has_editorial_policy": True,
        "has_contact_page": True,
        "has_privacy_policy": True,
        "has_affiliate_disclosure": True,
        "published_date": "2026-02-10",
        "category_hint": "general",
    }
    response = client.post("/api/v1/eeat/evaluate", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "overall_score" in data
    assert "pillars" in data
    assert data["pillars"]["Experience"]["score"] > 50.0
    assert data["suggested_author_schema"]["name"] == "Marcus Kane"


def test_route_evaluate_eeat_validation_error():
    # Content text too short (< 20 characters)
    payload = {
        "content_text": "Too short",
    }
    response = client.post("/api/v1/eeat/evaluate", json=payload)
    assert response.status_code == 422


def test_route_author_audit_success():
    payload = {
        "author_name": "Dr. Helena Shaw",
        "bio": "Dr. Shaw holds a PhD in Archaeology and has published peer-reviewed field investigations.",
        "credentials": ["PhD"],
        "same_as_links": ["https://orcid.org/0000-0001-9999-1111"],
        "publications_count": 8,
    }
    response = client.post("/api/v1/eeat/author-audit", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["author_name"] == "Dr. Helena Shaw"
    assert data["authority_score"] >= 60.0
    assert data["credential_level"] in ("EXPERT", "ACADEMIC_AUTHORITATIVE")


def test_route_author_audit_validation_error():
    # Author name empty
    payload = {
        "author_name": "",
    }
    response = client.post("/api/v1/eeat/author-audit", json=payload)
    assert response.status_code == 422


def test_route_get_benchmarks_success():
    response = client.get("/api/v1/eeat/benchmarks")
    assert response.status_code == 200
    data = response.json()
    assert "industry_benchmarks" in data
    assert "weights_by_ymyl" in data


def test_route_evaluate_eeat_exception_handling():
    with patch.object(EEATEngine, "evaluate_content", side_effect=RuntimeError("Simulated engine crash")):
        payload = {
            "content_text": "This is a valid long enough content text for testing error handling.",
        }
        response = client.post("/api/v1/eeat/evaluate", json=payload)
        assert response.status_code == 500
        assert "Failed to evaluate E-E-A-T content" in response.json()["detail"]


def test_route_author_audit_exception_handling():
    with patch.object(EEATEngine, "audit_author", side_effect=RuntimeError("Simulated audit crash")):
        payload = {
            "author_name": "Test Author",
        }
        response = client.post("/api/v1/eeat/author-audit", json=payload)
        assert response.status_code == 500
        assert "Failed to audit author entity" in response.json()["detail"]


def test_route_get_benchmarks_exception_handling():
    with patch.object(EEATEngine, "get_benchmarks", side_effect=RuntimeError("Simulated benchmark crash")):
        response = client.get("/api/v1/eeat/benchmarks")
        assert response.status_code == 500
        assert "Failed to retrieve E-E-A-T benchmarks" in response.json()["detail"]
