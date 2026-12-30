#!/usr/bin/env python3
"""Offline unit tests for evidence_interview_engine.py (TASK-265)."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import sys

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import evidence_interview_engine as eie  # noqa: E402


def _sample_construction_pages() -> list[dict]:
    return [
        {
            "url": "https://apexcosts.co.uk/",
            "title": "UK Construction Cost & Contract Consultancy | Apex Costs",
            "meta_description": "RICS chartered quantity surveyors advising UK contractors on NEC4 and JCT contracts.",
            "page_role": "home",
            "headings": [
                "Apex Costs Chartered Quantity Surveyors",
                "NEC4 Compensation Event Advisory",
            ],
            "text_blocks": [
                "Accept all cookies to improve your experience. Privacy preferences apply.",
                "Apex Costs is a RICS chartered consultancy serving London and Manchester contractors since 2014.",
                "Our team has resolved 94% of NEC4 compensation event disputes without formal adjudication across 180 UK projects.",
            ],
            "json_ld": {
                "@context": "https://schema.org",
                "@graph": [
                    {
                        "@type": "ProfessionalService",
                        "name": "Apex Costs",
                        "foundingDate": "2014",
                        "areaServed": ["London", "Manchester"],
                        "hasCredential": {"name": "RICS Regulated Practice #081245"},
                        "memberOf": "Chartered Institute of Arbitrators",
                        "aggregateRating": {
                            "ratingValue": 4.9,
                            "bestRating": 5,
                            "reviewCount": 62,
                        },
                    }
                ],
            },
        },
        {
            "url": "https://apexcosts.co.uk/services/nec4-advisory",
            "title": "NEC4 Compensation Event Assessment | Apex Costs",
            "page_role": "service",
            "headings": [
                "NEC4 Compensation Event Assessment",
                "JCT Final Account Negotiation",
            ],
            "text_blocks": [
                "Our 4-step commercial audit workflow completes initial entitlement reviews within 5 working days.",
            ],
            "json_ld": {
                "@type": "Service",
                "name": "NEC4 Compensation Event Assessment",
                "description": "Clause-by-clause NEC4 ECC Option A and C entitlement review with delay quantum modelling.",
                "offers": {
                    "@type": "Offer",
                    "name": "Fixed-Fee Entitlement Audit",
                    "price": 2400,
                    "priceCurrency": "GBP",
                },
            },
        },
        {
            "url": "https://apexcosts.co.uk/case-studies/rail-depot-nec4",
            "title": "Case Study: Rail Depot NEC4 Recovery | Apex Costs",
            "page_role": "case_study",
            "headings": ["£1.8m Compensation Event Recovery on Midlands Rail Depot"],
            "text_blocks": [
                "Client case study: on a Midlands rail depot project we audited 37 early warning notices and recovered £1.8m in agreed variations within 6 weeks.",
            ],
            "json_ld": None,
        },
        {
            "url": "https://apexcosts.co.uk/reviews",
            "title": "Client Reviews | Apex Costs",
            "page_role": "reviews",
            "headings": ["Verified Client Feedback"],
            "text_blocks": [],
            "json_ld": {
                "@type": "Review",
                "author": {"name": "Commercial Director, Tier-2 Civils"},
                "reviewBody": "Apex Costs turned a stalled NEC4 final account into a signed settlement in 19 days.",
            },
        },
    ]


def _sample_plumbing_pages() -> list[dict]:
    return [
        {
            "url": "https://brumplumb.co.uk/",
            "title": "24/7 Emergency Plumber Birmingham | BrumPlumb Heating",
            "page_role": "home",
            "headings": ["Gas Safe Emergency Boiler Repair in Birmingham"],
            "text_blocks": [
                "BrumPlumb Heating is Gas Safe registered (#619204) with 45-minute average emergency call-out across Birmingham.",
                "Fixed emergency call-out fee starts at £85 with a 12-month workmanship guarantee.",
            ],
            "json_ld": {
                "@type": "LocalBusiness",
                "name": "BrumPlumb Heating",
                "address": {"addressLocality": "Birmingham", "addressCountry": "UK"},
            },
        },
        {
            "url": "https://brumplumb.co.uk/services/boiler-repair",
            "title": "Emergency Boiler Repair | BrumPlumb Heating",
            "page_role": "service",
            "headings": ["Emergency Boiler Repair", "Annual Gas Safety Certificates"],
            "text_blocks": [
                "Every engineer carries Worcester Bosch and Vaillant diagnostic kits for first-visit fixes.",
            ],
            "json_ld": None,
        },
    ]


def _sample_saas_pages() -> list[dict]:
    return [
        {
            "url": "https://metricpulse.io/",
            "title": "Cloud Telemetry Analytics Platform | MetricPulse",
            "page_role": "home",
            "headings": ["Enterprise SaaS API Observability Dashboard"],
            "text_blocks": [
                "MetricPulse processes 4.2 billion API events daily with 99.98% measured SLA uptime and SOC 2 Type II compliance.",
                "Plans start at $299 per month for 10 seats with native Slack and Datadog integration.",
            ],
            "json_ld": {
                "@type": "SoftwareApplication",
                "name": "MetricPulse",
                "description": "Real-time cloud API latency dashboard and automated anomaly workflow for enterprise B2B engineering teams.",
            },
        }
    ]


def test_extract_evidence_from_site_content_json_ld_and_text_blocks() -> None:
    result = eie.extract_evidence_from_site_content(
        _sample_construction_pages(),
        "https://apexcosts.co.uk",
    )

    assert result["schema_version"] == eie.SCHEMA_VERSION
    assert result["domain"] == "apexcosts.co.uk"
    assert result["pages_analyzed"] == 4
    assert result["extracted_count"] == len(result["extracted_evidence"])
    assert result["extracted_count"] >= 6

    profile = result["site_profile"]
    assert profile["brand_name"] == "Apex Costs"
    assert profile["site_type"] == "professional_services"
    assert "NEC4 Compensation Event Assessment" in profile["services_detected"]
    assert "London" in profile["locations_detected"]
    assert set(profile["page_roles_found"]) >= {"home", "service", "case_study", "reviews"}

    categories = set(result["categories_found"])
    assert {"credential", "testimonial", "pricing", "measurement"} <= categories

    # Every extracted item is unverified candidate with finite confidence & 16-char fingerprint
    for item in result["extracted_evidence"]:
        assert item["verified"] is False
        assert item["origin"] == "extracted"
        assert 0.1 <= item["confidence"] <= 0.99
        assert len(item["fingerprint"]) == 16
        assert item["source"].startswith("https://apexcosts.co.uk")
        assert "accept all cookies" not in item["statement"].lower()


def test_extract_evidence_distinct_sites_produce_distinct_profiles() -> None:
    plumb = eie.extract_evidence_from_site_content(_sample_plumbing_pages(), "https://brumplumb.co.uk")
    saas = eie.extract_evidence_from_site_content(_sample_saas_pages(), "https://metricpulse.io")

    assert plumb["site_profile"]["site_type"] == "local_service"
    assert saas["site_profile"]["site_type"] == "b2b_saas"
    assert plumb["site_profile"]["brand_name"] == "BrumPlumb Heating"
    assert saas["site_profile"]["brand_name"] == "MetricPulse"
    assert plumb["site_profile"]["locations_detected"] != saas["site_profile"]["locations_detected"]
    assert {i["statement"] for i in plumb["extracted_evidence"]}.isdisjoint(
        {i["statement"] for i in saas["extracted_evidence"]}
    )


def test_extract_evidence_handles_malformed_urls_json_ld_and_non_finite_values() -> None:
    malformed_pages = [
        "not-a-dict",  # type: ignore[list-item]
        {
            "url": "http://[::1",
            "title": "Broken\x00Title",
            "page_role": "home",
            "headings": [None, {"text": "Valid Heading"}],
            "text_blocks": [
                "Our ISO 9001 certified audit completes within 48 hours with 98% accuracy.",
            ],
            "json_ld": [
                "{broken json",
                '{"@type": "Offer", "price": NaN, "priceCurrency": "GBP"}',
                '{"@type": "Offer", "price": Infinity}',
            ],
        },
        {
            "url": "http://example.com:99999/bad-port",
            "page_role": "pricing",
            "text_blocks": ["Fixed transparent pricing starts at £150 per hour."],
            "json_ld": None,
        },
    ]

    result = eie.extract_evidence_from_site_content(malformed_pages, "http://[::1\x00bad")
    assert result["pages_analyzed"] == 2
    assert result["extracted_count"] >= 2
    # Must serialize strictly under RFC-8259
    encoded = json.dumps(result, allow_nan=False)
    assert "NaN" not in encoded and "Infinity" not in encoded


def test_generate_tailored_questions_computes_exact_missing_categories_and_verification_prompts() -> None:
    profile = {
        "domain": "apexcosts.co.uk",
        "brand_name": "Apex Costs",
        "site_type": "professional_services",
        "services_detected": ["NEC4 Compensation Event Assessment", "JCT Final Account Negotiation"],
        "locations_detected": ["London", "Manchester"],
    }
    existing_verified = [
        {
            "type": "credential",
            "statement": "RICS Regulated Practice #081245 since 2014.",
            "source": "https://apexcosts.co.uk/about",
            "verified": True,
        },
        {
            "type": "policy",
            "statement": "Carries £5m professional indemnity insurance covering UK NEC4 advisory.",
            "source": "https://apexcosts.co.uk/terms",
            "verified": True,
        },
    ]
    extracted_unverified = [
        {
            "type": "testimonial",
            "statement": "Apex Costs is rated 4.9/5 across 62 reviews.",
            "source": "https://apexcosts.co.uk/",
            "confidence": 0.92,
            "verified": False,
            "origin": "extracted",
        }
    ]

    out = eie.generate_tailored_questions(
        site_url="https://apexcosts.co.uk",
        keyword="NEC4 compensation event assessment",
        site_profile=profile,
        extracted_evidence=extracted_unverified,
        existing_evidence=existing_verified,
    )

    assert out["schema_version"] == eie.SCHEMA_VERSION
    assert out["generation_mode"] == "deterministic"
    assert "credential" in out["covered_categories"]
    assert "policy" in out["covered_categories"]
    assert "credential" not in out["missing_categories"]
    assert "policy" not in out["missing_categories"]

    # Unverified testimonial must remain missing and trigger needs_verification=True
    assert "testimonial" in out["missing_categories"]
    assert "case_study" in out["missing_categories"]
    assert "process" in out["missing_categories"]
    assert out["unverified_extracted_count"] == 1

    by_cat = {q["category"]: q for q in out["questions"]}
    assert by_cat["testimonial"]["needs_verification"] is True
    assert "4.9/5" in by_cat["testimonial"]["question"]
    assert by_cat["case_study"]["needs_verification"] is False
    assert "Apex Costs" in by_cat["case_study"]["question"]
    assert "NEC4 compensation event assessment" in by_cat["case_study"]["question"]


def test_generate_tailored_questions_site_and_keyword_specific_not_boilerplate() -> None:
    site_a = eie.extract_evidence_from_site_content(_sample_construction_pages(), "https://apexcosts.co.uk")
    site_b = eie.extract_evidence_from_site_content(_sample_plumbing_pages(), "https://brumplumb.co.uk")

    q_a = eie.generate_tailored_questions(
        site_url="https://apexcosts.co.uk",
        keyword="NEC4 compensation event assessment",
        site_profile=site_a["site_profile"],
        extracted_evidence=[],
        existing_evidence=[],
    )
    q_b = eie.generate_tailored_questions(
        site_url="https://brumplumb.co.uk",
        keyword="24/7 emergency boiler repair Birmingham",
        site_profile=site_b["site_profile"],
        extracted_evidence=[],
        existing_evidence=[],
    )

    texts_a = {q["question"] for q in q_a["questions"]}
    texts_b = {q["question"] for q in q_b["questions"]}
    assert texts_a.isdisjoint(texts_b)
    assert all("Apex Costs" in t and "NEC4 compensation event assessment" in t for t in texts_a)
    assert all("BrumPlumb Heating" in t and "24/7 emergency boiler repair Birmingham" in t for t in texts_b)


def test_generate_tailored_questions_llm_callable_happy_partial_and_fallback() -> None:
    profile = {
        "domain": "metricpulse.io",
        "brand_name": "MetricPulse",
        "site_type": "b2b_saas",
        "services_detected": ["API Latency Monitoring"],
        "locations_detected": ["London"],
        "required_categories": ["measurement", "case_study", "credential"],
    }

    # 1. Happy path with fenced JSON covering all missing categories
    captured_prompts: list[str] = []

    def fake_llm_full(prompt: str) -> str:
        captured_prompts.append(prompt)
        return """```json
        {
          "questions": [
            {"category": "measurement", "question": "What p99 ingestion latency did MetricPulse record in Q4 for API latency monitoring?", "why_it_matters": "Proves telemetry speed.", "answer_hint": "Share p99 ms + event volume."},
            {"category": "case_study", "question": "Which enterprise engineering team cut MTTR with MetricPulse API latency monitoring?", "why_it_matters": "Shows customer impact.", "answer_hint": "Before/after MTTR."},
            {"category": "credential", "question": "When was MetricPulse's latest SOC 2 Type II report issued and by which auditor?", "why_it_matters": "Confirms security posture.", "answer_hint": "Auditor name + date."}
          ]
        }
        ```"""

    full_res = eie.generate_tailored_questions(
        site_url="https://metricpulse.io",
        keyword="enterprise API latency monitoring",
        site_profile=profile,
        extracted_evidence=[],
        existing_evidence=[],
        llm_callable=fake_llm_full,
    )
    assert len(captured_prompts) == 1
    assert "MetricPulse" in captured_prompts[0]
    assert "enterprise API latency monitoring" in captured_prompts[0]
    assert full_res["generation_mode"] == "ai"
    assert full_res["llm_fallback_reason"] == ""
    assert all(q["source_mode"] == "ai" for q in full_res["questions"])
    assert len(full_res["questions"]) == 3

    # 2. Partial AI response triggers deterministic fill for uncovered categories
    def fake_llm_partial(_prompt: str) -> list[dict]:
        return [
            {
                "category": "measurement",
                "question": "What exact daily API volume does MetricPulse sustain at 99.98% uptime?",
                "why_it_matters": "Backs uptime claim.",
            }
        ]

    partial_res = eie.generate_tailored_questions(
        site_url="https://metricpulse.io",
        keyword="enterprise API latency monitoring",
        site_profile=profile,
        extracted_evidence=[],
        existing_evidence=[],
        llm_callable=fake_llm_partial,
    )
    assert partial_res["generation_mode"] == "ai_with_deterministic_fill"
    modes = {q["category"]: q["source_mode"] for q in partial_res["questions"]}
    assert modes == {
        "measurement": "ai",
        "case_study": "deterministic",
        "credential": "deterministic",
    }

    # 3. Throwing LLM falls back cleanly without crashing
    def fake_llm_error(_prompt: str) -> str:
        raise RuntimeError("local model offline")

    err_res = eie.generate_tailored_questions(
        site_url="https://metricpulse.io",
        keyword="enterprise API latency monitoring",
        site_profile=profile,
        extracted_evidence=[],
        existing_evidence=[],
        llm_callable=fake_llm_error,
    )
    assert err_res["generation_mode"] == "deterministic"
    assert "RuntimeError: local model offline" in err_res["llm_fallback_reason"]
    assert len(err_res["questions"]) == 3

    # 4. Non-finite JSON constant (NaN) from LLM rejected and falls back cleanly
    def fake_llm_nan(_prompt: str) -> str:
        return '{"questions": [{"category": "measurement", "question": "Q?", "score": NaN}]}'

    nan_res = eie.generate_tailored_questions(
        site_url="https://metricpulse.io",
        keyword="enterprise API latency monitoring",
        site_profile=profile,
        extracted_evidence=[],
        existing_evidence=[],
        llm_callable=fake_llm_nan,
    )
    assert nan_res["generation_mode"] == "deterministic"
    assert "Non-finite JSON constant" in nan_res["llm_fallback_reason"]


def test_compile_interview_answers_to_evidence_canonical_readiness_and_sha256() -> None:
    qa_pairs = [
        {
            "category": "measurement",
            "question": "What SLA outcome have you measured?",
            "answer": "94% of NEC4 compensation events settled without adjudication across 180 UK projects (2021-2025).",
            "source": "Internal Commercial Register 2025",
        },
        {
            "category": "case_study",
            "question": "Share a client project.",
            "answer": "Recovered £1.8m in agreed variations on a Midlands rail depot contract within 6 weeks.",
        },
        {"category": "pricing", "answer": ""},
        {"category": "process", "answer": "n/a"},
        {"category": "policy", "answer": "skip"},
        {"category": "team", "answer": "short"},
    ]
    verified_extracted = [
        {
            "type": "credential",
            "statement": "Apex Costs — Credential: RICS Regulated Practice #081245.",
            "source": "https://apexcosts.co.uk/",
            "verified": True,
        },
        {
            "type": "testimonial",
            "statement": "Unverified extracted review that must be ignored.",
            "source": "https://apexcosts.co.uk/reviews",
            "verified": False,
        },
        # Duplicate of verified credential — must deduplicate cleanly
        {
            "type": "credential",
            "statement": "Apex Costs — Credential: RICS Regulated Practice #081245.",
            "source": "https://apexcosts.co.uk/",
            "verified": True,
        },
    ]

    compiled = eie.compile_interview_answers_to_evidence(
        site_url="https://apexcosts.co.uk",
        qa_pairs=qa_pairs,
        verified_extracted=verified_extracted,
        site_type="professional_services",
    )

    assert compiled["schema_version"] == eie.SCHEMA_VERSION
    assert compiled["evidence_count"] == 3
    assert compiled["skipped_answers_count"] == 4
    assert compiled["l4_904_ready"] is True
    assert set(compiled["covered_categories"]) >= {"credential", "measurement", "case_study"}

    # Canonical items strictly 3 keys only
    for item in compiled["first_party_evidence"]:
        assert list(item.keys()) == ["type", "statement", "source"]
        assert "Unverified extracted review" not in item["statement"]

    # Verified items preserve verified=True and accurate origins
    origins = {item["origin"] for item in compiled["verified_items"]}
    assert origins == {"interview", "extracted_verified"}
    assert all(item["verified"] is True for item in compiled["verified_items"])

    # Deterministic SHA-256 over canonical items
    expected_sha = hashlib.sha256(
        json.dumps(
            compiled["first_party_evidence"],
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    assert compiled["sha256"] == expected_sha

    # Insufficient evidence (<3 items or <2 categories) -> l4_904_ready=False
    insufficient = eie.compile_interview_answers_to_evidence(
        site_url="https://apexcosts.co.uk",
        qa_pairs=[qa_pairs[0]],
        verified_extracted=[],
        site_type="professional_services",
    )
    assert insufficient["evidence_count"] == 1
    assert insufficient["l4_904_ready"] is False


def test_end_to_end_extract_interview_compile_flow_strict_json() -> None:
    extracted = eie.extract_evidence_from_site_content(
        _sample_construction_pages(),
        "https://apexcosts.co.uk",
    )
    interview = eie.generate_tailored_questions(
        site_url="https://apexcosts.co.uk",
        keyword="NEC4 compensation event assessment",
        site_profile=extracted["site_profile"],
        extracted_evidence=extracted["extracted_evidence"],
        existing_evidence=[],
    )
    qa_pairs = [
        {
            "category": q["category"],
            "question": q["question"],
            "answer": f"Confirmed first-party proof for {q['category']} on Apex Costs NEC4 projects with 2025 audit.",
        }
        for q in interview["questions"][:3]
    ]
    approved = [dict(extracted["extracted_evidence"][0], verified=True)]
    compiled = eie.compile_interview_answers_to_evidence(
        site_url="https://apexcosts.co.uk",
        qa_pairs=qa_pairs,
        verified_extracted=approved,
        site_type=extracted["site_profile"]["site_type"],
    )

    assert compiled["l4_904_ready"] is True
    assert compiled["evidence_count"] >= 3
    for payload in (extracted, interview, compiled):
        dumped = json.dumps(payload, allow_nan=False)
        assert isinstance(dumped, str) and len(dumped) > 50


def test_ast_hygiene_no_utcnow_guarded_urlparse_strict_json_and_style() -> None:
    src_path = SCRIPTS_DIR / "evidence_interview_engine.py"
    source = src_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(src_path))

    # 1. Zero datetime.utcnow / utcfromtimestamp
    forbidden_dt = {"utcnow", "utcfromtimestamp"}
    dt_hits = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr in forbidden_dt
    ]
    assert dt_hits == [], f"Found deprecated UTC call(s) on lines {dt_hits}"

    # 2. Every json.dump / json.dumps must pass allow_nan=False
    bad_json_calls: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in ("dump", "dumps"):
                kw = {k.arg: k.value for k in node.keywords}
                val = kw.get("allow_nan")
                if not (isinstance(val, ast.Constant) and val.value is False):
                    bad_json_calls.append(node.lineno)
    assert bad_json_calls == [], f"json.dump(s) missing allow_nan=False at lines {bad_json_calls}"

    # 3. Every urlparse / urlsplit call must be inside a try/except ValueError (or Exception)
    parent_map: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_map[child] = parent

    unguarded_url: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn_name = (
                node.func.id
                if isinstance(node.func, ast.Name)
                else (node.func.attr if isinstance(node.func, ast.Attribute) else "")
            )
            if fn_name in ("urlparse", "urlsplit"):
                cur: ast.AST | None = node
                guarded = False
                while cur is not None:
                    if isinstance(cur, ast.Try):
                        for h in cur.handlers:
                            if h.type is None:
                                guarded = True
                            elif isinstance(h.type, ast.Name) and h.type.id in ("ValueError", "Exception"):
                                guarded = True
                            elif isinstance(h.type, ast.Tuple) and any(
                                isinstance(e, ast.Name) and e.id in ("ValueError", "Exception")
                                for e in h.type.elts
                            ):
                                guarded = True
                    cur = parent_map.get(cur)
                if not guarded:
                    unguarded_url.append(node.lineno)
    assert unguarded_url == [], f"Unguarded urlparse/urlsplit at lines {unguarded_url}"

    # 4. Forbidden 5-letter style check (concatenated so this file doesn't contain it literally)
    forbidden_seq = "in" + "fer"
    assert forbidden_seq not in source.lower()
