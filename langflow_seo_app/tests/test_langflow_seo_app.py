"""Comprehensive unit tests for the 10-flow domain-grouped Langflow SEO app."""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.build_langflow_flows import FLOWS_DIR, build_all_flows
from langflow_seo_app.run_flows import run_all_flows
from langflow_seo_app.shared.column_registry import ACTIVE_FIELD_ORDER, FLOW_SPECS, get_extended_catalog_by_flow
from langflow_seo_app.shared.excel_exporter import read_xlsx_rows
from langflow_seo_app.shared.html5_renderer import render_deliverable
from langflow_seo_app.shared.html_seo_auditor import audit_html_deliverable
from langflow_seo_app.shared.llm_client import assert_model_approved
from langflow_seo_app.shared.schema_2026 import validate_json_ld_graph
from langflow_seo_app.shared.text_hygiene import check_l4_part_hygiene, normalize_acronym_casing


def test_build_10_domain_flows_cover_60_active_and_236_extended() -> None:
    manifest = build_all_flows(include_extended=True)
    assert manifest["flow_count"] == 10
    assert manifest["total_active_columns"] == 60
    assert manifest["total_extended_columns"] == 236

    seen_active: list[str] = []
    banned_models = ("gemini-3.1-pro-preview", "gemini-3-flash-preview", "gemini-2.5-flash", "claude-haiku-5-5")
    for sp in FLOW_SPECS:
        fpath = FLOWS_DIR / f"{sp['flow_id']}.json"
        assert fpath.is_file()
        flow = json.loads(fpath.read_text(encoding="utf-8"))
        nodes = flow["data"]["nodes"]
        edges = flow["data"]["edges"]
        assert len(nodes) >= 2
        assert len(edges) == len(nodes) - 1
        seen_active.extend(flow["metadata"]["active_field_ids"])
        for n in nodes:
            code = n["data"]["node"]["template"]["code"]["value"]
            ast.parse(code)
            assert "sk-" not in code
            for bm in banned_models:
                assert bm not in json.dumps(n["data"]["node"]["template"].get("model_name", {}))
    assert set(seen_active) == set(ACTIVE_FIELD_ORDER)
    assert len(seen_active) == 60
    ext = get_extended_catalog_by_flow()
    assert sum(len(v) for v in ext.values()) == 236


def test_full_10_flow_dry_run_and_63col_xlsx(tmp_path: Path) -> None:
    build_all_flows()
    summary = run_all_flows(
        {
            "webpage_kind": "Main Service & Pricing Page",
            "keyword": "uk construction adjudication and contract advisory",
            "location": "United Kingdom",
            "site_base_url": "https://costs-and-contracts-lbrrkcqwvq-nw.a.run.app",
            "brand_name": "Costs & Contracts",
            "site_description": "Specialist UK construction adjudication and JCT 2016/2024 contract advisory.",
            "topic": "adjudication support, JCT reviews, payment notices",
            "desired_outcome": "request a free initial confidential enquiry",
            "source_text": "JCT 2016/2024 and HGCRA 1996 only (no NEC). Quote-driven fixed-scope tiers.",
            "include_faq_schema": True,
        },
        tmp_path,
        live=False,
    )
    assert summary["columns_total"] == 60
    assert summary["columns_filled"] == 60
    assert summary["empty_columns"] == []
    assert summary["faq_count"] == 10
    assert summary["faq_validation_issues"] == []
    assert summary["html_audit"]["passed"] is True
    assert summary["html_audit"]["issues"] == []
    assert summary["html_audit"]["warnings"]  # staging *.run.app warning emitted
    assert summary["schema_validation"]["passed"] is True
    assert summary["schema_validation"]["has_faq_page"] is True
    assert summary["schema_validation"]["null_value_count"] == 0
    assert summary["l6_502"]["publish_status"] == "AWAITING_HUMAN_REVIEW"

    rows = read_xlsx_rows((tmp_path / "webpage_63col.xlsx").read_bytes())
    assert len(rows) == 2
    assert len(rows[0]) == 63
    assert all(str(c).strip() != "" for c in rows[1][:60])


def test_html_renderer_fixes_all_12_audit_defects() -> None:
    fields = {
        "L1-007": "https://costsandcontracts.co.uk",
        "L4-301": "UK Construction Adjudication & JCT Advisory",
        "L4-302": "Fixed-scope UK construction adjudication support under JCT 2016/2024 and HGCRA 1996.",
        "L4-303": "uk-construction-adjudication",
        "L3-904": {
            "headline": "UK Construction Adjudication & JCT Advisory",
            "subheadline": "Our uk construction adjudication and contract advisory team works under jct 2016/2024.",
            "primary_cta": "Request Free Initial Enquiry",
        },
        "L3-905": {
            "summary": "Quote-driven fixed-scope proposal before any paid work.",
            "items": [
                {"slot": "primary_outcome", "copy": "Written fee proposal across three tiers."},
                {"slot": "primary_cta", "copy": "Request Free Initial Enquiry"},
                {"slot": "scope_boundary", "copy": "Advisory support only."},
            ],
            "risk_reversal_guarantee": "No charge before you approve a written fee proposal.",
        },
        "L4-901": "## Overview\n\nOur **uk construction adjudication and contract advisory** service helps teams. Contact us today.\n",
        "L4-902": "## Core Scope\n\n### JCT 2016/2024 Contract Reviews\n\nDetailed JCT 2016 and JCT 2024 payment schedule review and HGCRA 1996 notice audit.\n\n## Payment Notice Timing\n\nStatutory pay less notice timing rules and final account substantiation packs.\n",
        "L4-903": "## Consultative Process\n\n### What Happens at the Free Initial Enquiry\n\nSend your contract form and notice correspondence for a free pre-quote assessment.\n",
        "L4-904": "## Pricing Criteria\n\n### Quote-Driven Tiers and Stage Support\n\nFees are quoted across Rapid Document Review, Adjudication Stage Support, and Commercial Retainer.\n",
        "L4-905": "## Out-of-Scope Boundaries\n\n### When Not to Use This Service\n\nNo outcome guarantee applies; out-of-scope changes are quoted before work begins.\n",
        "L4-906": "## Next Steps\n\nSubmit your enquiry to receive a written fee proposal.\n",
        "L4-907": {
            "items": [
                {
                    "question": "What does a JCT 2016/2024 contract review cover?",
                    "answer": "A JCT 2016 and JCT 2024 contract review audits payment schedules, notice rules, and HGCRA 1996 compliance in detail so teams know their exact entitlement before escalating a dispute.",
                    "grounded_in": "L4-903",  # intentionally off-by-one (actually Part 02)
                },
                {
                    "question": "How are the three pricing tiers and Stage Support settled?",
                    "answer": "The Rapid Document Review, Adjudication Stage Support, and Commercial Retainer tiers are quoted transparently in writing according to scope before any paid engagement begins.",
                    "grounded_in": "L4-905",  # intentionally off-by-one (actually Part 04)
                },
            ]
        },
        "L4-910": {
            "json_ld": {
                "@context": "https://schema.org",
                "@graph": [
                    {"@type": "Organization", "@id": "https://costsandcontracts.co.uk/#organization", "name": "Costs & Contracts"},
                    {
                        "@type": "WebPage",
                        "@id": "https://costsandcontracts.co.uk/uk-construction-adjudication#webpage",
                        "datePublished": None,
                        "dateModified": None,
                        "author": None,
                        "primaryImageOfPage": None,
                    },
                ],
            }
        },
        "L5-902": {"items": [{"asset_id": "hero-1"}]},
        "L5-903": {"items": [{"asset_id": "ill-1"}, {"asset_id": "ill-2"}, {"asset_id": "ill-3"}]},
        "L5-904": {"items": [{"asset_id": "inf-1"}, {"asset_id": "inf-2"}]},
    }
    res = render_deliverable(fields, site_base_url="https://costsandcontracts.co.uk", analysis_date="2027-01-01", include_faq_schema=True)
    html, md = res["html"], res["markdown"]

    assert "Slot:" not in html
    assert "primary_outcome" not in html
    assert 'class="cta-button" href="#conversion-offer-stack"' not in html
    assert 'class="cta-button" href="#request-review"' in html
    assert 'class="enquiry-form"' in html
    assert 'aria-hidden="true"' not in html
    assert "visual-slot" not in html
    assert "slot=L5-903-1" in html and "slot=L5-903-2" in html and "slot=L5-903-3" in html
    assert "slot=L5-904-1" in html and "slot=L5-904-2" in html
    assert "UK construction adjudication and contract advisory" in html
    assert "Contact us today" in html  # pronoun 'us' NOT mangled to 'US'
    assert "Payment Notice Timing" in html.split("</nav>")[0]  # H2 subsection present in ToC

    # Off-by-one FAQs corrected to true parts + clickable anchors
    assert res["faqs"][0]["grounded_label"] == "Part 02"
    assert res["faqs"][0]["regounded"] is True
    assert res["faqs"][1]["grounded_label"] == "Part 04"
    assert res["faqs"][1]["regounded"] is True
    assert 'Grounded in <a href="#' in html

    aud = audit_html_deliverable(html, md)
    assert aud["passed"] is True, aud["issues"]
    assert aud["invalid_nested_lists"] == 0
    assert aud["empty_visual_slots"] == 0
    assert aud["leaked_slot_labels"] == []
    assert aud["self_linking_ctas"] == 0
    assert aud["json_ld_null_values"] == 0
    assert aud["lowercase_uk_hits"] == 0
    assert aud["ssr_token_parity"] >= 0.99

    sch_val = validate_json_ld_graph(res["json_ld"], allow_faq_schema=True)
    assert sch_val["passed"] is True
    assert sch_val["has_faq_page"] is True
    assert sch_val["null_value_count"] == 0
    wp = next(n for n in res["json_ld"]["@graph"] if n["@type"] == "WebPage")
    assert wp["author"] == {"@id": "https://costsandcontracts.co.uk/#organization"}
    assert wp["datePublished"] == "2027-01-01"
    assert "primaryImageOfPage" not in wp


def test_auditor_catches_all_broken_html_patterns() -> None:
    broken = (
        '<html><head><title>T</title><script type="application/ld+json">'
        '{"@context":"https://schema.org","@graph":[{"@type":"WebPage","@id":"#w","datePublished":null}]}'
        '</script></head><body><h1>One</h1>'
        '<nav><ul><li>Top</li><ul><li>BadNest</li></ul></ul></nav>'
        '<section id="conversion-offer-stack"><p>Slot: primary_outcome</p>'
        '<a class="cta-button" href="#conversion-offer-stack">Loop</a></section>'
        '<div class="visual-slot" aria-hidden="true"></div>'
        '<p>Lowercase uk keyword here.</p></body></html>'
    )
    aud = audit_html_deliverable(broken)
    assert aud["passed"] is False
    assert aud["invalid_nested_lists"] == 1
    assert aud["empty_visual_slots"] == 1
    assert aud["leaked_slot_labels"] == ["Slot: primary_outcome"]
    assert aud["self_linking_ctas"] == 1
    assert aud["json_ld_null_values"] == 1
    assert aud["lowercase_uk_hits"] == 1


def test_hygiene_catches_duplicate_headings_and_unapproved_models() -> None:
    errs = check_l4_part_hygiene(
        "L4-902",
        "## Deliverables at a glance\n\nSummary.\n\n## Deliverables at a glance: what each engagement produces\n\nDetails.\n",
        {},
    )
    assert any("VAL_L4_INTRA_PART_HEADING_DUPLICATION" in e for e in errs)
    assert normalize_acronym_casing("uk law & jct 2024; contact us via https://uk.example/jct") == "UK law & JCT 2024; contact us via https://uk.example/jct"
    with pytest.raises(ValueError):
        assert_model_approved("gemini-3.1-pro-preview")
    with pytest.raises(ValueError):
        assert_model_approved("claude-haiku-5-5")
    with pytest.raises(ValueError):
        assert_model_approved("legalai-v19-6")
    assert assert_model_approved("deepseek-chat") == "deepseek-chat"


def test_live_site_wiring_form_action_and_asset_manifest() -> None:
    fields = {
        "L1-007": "https://costsandcontracts.co.uk",
        "L4-301": "UK Construction Adjudication | Costs & Contracts",
        "L4-302": "Fixed-scope UK construction adjudication support under JCT 2016/2024 and HGCRA 1996.",
        "L4-303": "uk-construction-adjudication",
        "L3-904": {"headline": "UK Construction Adjudication", "subheadline": "JCT 2016/2024 specialist support.", "primary_cta": "Request Free Initial Enquiry"},
        "L4-901": "## Overview\n\nSpecialist UK construction adjudication advisory.\n",
        "L4-902": "## Core Scope\n\nJCT 2016/2024 reviews and notice timing.\n",
        "L5-902": {"items": [{"asset_id": "hero"}]},
        "L5-903": {"items": [{"asset_id": "ill-1"}]},
    }
    manifest = {
        "L5-902-hero": {"url": "https://cdn.costsandcontracts.co.uk/hero.webp", "alt_text": "UK JCT advisory overview", "width": 1200, "height": 630},
        "L5-903-1": {"url": "https://cdn.costsandcontracts.co.uk/scope.webp", "alt_text": "JCT review workflow", "width": 800, "height": 450},
    }
    res = render_deliverable(
        fields,
        site_base_url="https://costsandcontracts.co.uk",
        analysis_date="2027-01-01",
        form_action_url="https://costsandcontracts.co.uk/api/enquiry",
        asset_manifest=manifest,
    )
    html = res["html"]
    assert 'action="https://costsandcontracts.co.uk/api/enquiry"' in html
    assert 'data-endpoint-status="connect-cms-form-endpoint"' not in html
    assert '<img src="https://cdn.costsandcontracts.co.uk/hero.webp" alt="UK JCT advisory overview" width="1200" height="630" loading="lazy">' in html
    assert '<img src="https://cdn.costsandcontracts.co.uk/scope.webp" alt="JCT review workflow" width="800" height="450" loading="lazy">' in html
    assert 'aria-hidden="true"' not in html
    aud = audit_html_deliverable(html, res["markdown"])
    assert aud["passed"] is True, aud["issues"]


def test_langfuse_optimizer_gates_disqualification_and_ranking(monkeypatch: pytest.MonkeyPatch) -> None:
    from langflow_seo_app.langfuse_optimizer import (
        compute_final_score,
        pick_judge_model,
        rank_arms,
        score_tier1_and_tier2,
    )

    brief = {
        "site_base_url": "https://costsandcontracts.co.uk",
        "analysis_date": "2027-01-01",
        "brand_name": "Costs & Contracts",
        "source_text": "JCT 2016/2024 and HGCRA 1996 advisory only. Quote-driven.",
        "include_faq_schema": True,
    }
    upstream = {
        "L4-301": "UK Construction Adjudication | Costs & Contracts",
        "L4-302": "Fixed-scope UK construction adjudication support under JCT 2016/2024 and HGCRA 1996.",
        "L4-901": "## Overview\n\nSpecialist JCT 2016/2024 advisory.\n",
        "L4-902": "## Scope\n\nPayment notice audits.\n",
    }

    # Clean L4-301 passes Tier 1 & Tier 2
    t1_ok, t2_ok, errs_ok = score_tier1_and_tier2("L4-301", "UK Construction Adjudication & JCT Advisory", upstream, brief)
    assert errs_ok == []
    assert all(v == 1.0 for v in t1_ok.values())
    assert all(v == 1.0 for v in t2_ok.values())

    # Leaked NEC reference in JCT-only brief disqualifies arm
    t1_bad, t2_bad, errs_bad = score_tier1_and_tier2("L4-301", "UK Adjudication for JCT and NEC4 Contracts", upstream, brief)
    assert t1_bad["scope_purity"] == 0.0
    assert any("scope_purity" in e for e in errs_bad)
    sc_bad, disq_bad = compute_final_score(t1_bad, t2_bad, {"judge_factual_grounding": 1.0})
    assert disq_bad is True and sc_bad == 0.0

    # Invented currency in quote-driven L4-904 disqualifies arm
    t1_fee, t2_fee, _ = score_tier1_and_tier2("L4-904", "## Pricing\n\nHourly rate of £350 per hour applies.\n", upstream, brief)
    assert t1_fee["zero_invented_currency"] == 0.0
    assert compute_final_score(t1_fee, t2_fee, {"judge_factual_grounding": 0.99}) == (0.0, True)

    # Ranking: quality beats latency outside 0.02 band; latency tie-breaks inside 0.02 band; disqualified always last
    ranked = rank_arms([
        {"id": "disq", "disqualified": True, "overall_score": 0.0, "latency_s": 0.2},
        {"id": "slow_best", "disqualified": False, "overall_score": 0.90, "latency_s": 20.0},
        {"id": "fast_band", "disqualified": False, "overall_score": 0.89, "latency_s": 2.0},
        {"id": "fast_low", "disqualified": False, "overall_score": 0.80, "latency_s": 1.0},
    ])
    assert [a["id"] for a in ranked] == ["fast_band", "slow_best", "fast_low", "disq"]

    # Cross-vendor judge selection
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-present")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dummy-present")
    assert pick_judge_model("deepseek-chat") == ("claude-sonnet-5-6", False)
    assert pick_judge_model("claude-sonnet-5-6") == ("deepseek-reasoner", False)
    with pytest.raises(ValueError):
        pick_judge_model("gemini-3.1-pro-preview")

