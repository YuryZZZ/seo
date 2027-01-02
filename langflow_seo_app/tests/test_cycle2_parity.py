"""Cycle 2 parity tests for standalone CrossSectionAuditNode (10/10), HTML5RenderNode, and html5_renderer."""
from __future__ import annotations

import ast
import base64
import copy
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.run_flows import _DataShim, _shims
from langflow_seo_app.shared.html5_renderer import _format_offer_stack, render_deliverable
from langflow_seo_app.shared.html_seo_auditor import audit_html_deliverable
from langflow_seo_app.shared.schema_2026 import count_null_values, validate_json_ld_graph

NODES_DIR = REPO_ROOT / "langflow_seo_app" / "nodes"


def _load_node_module(filename: str) -> dict[str, Any]:
    code = (NODES_DIR / filename).read_text(encoding="utf-8")
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("langflow_seo_app"):
            raise AssertionError(f"{filename} must be standalone (found import from {node.module})")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("langflow_seo_app"):
                    raise AssertionError(f"{filename} must be standalone (found import {alias.name})")
    ns: dict[str, Any] = {}
    exec(compile(code, str(NODES_DIR / filename), "exec"), ns)
    return ns


def _exec_node(filename: str, class_name: str, **attrs: Any) -> Any:
    ns = _load_node_module(filename)
    inst = ns[class_name]()
    for k, v in attrs.items():
        setattr(inst, k, v)
    return inst


def _make_10_faqs(domain: str = "jct") -> list[dict[str, Any]]:
    if domain == "saas":
        return [
            {
                "question": f"How does cohort metric workflow {i} keep warehouse data accurate?",
                "answer": (
                    f"Cohort metric workflow {i} reconciles product events with billing ledger snapshots "
                    "every fifteen minutes so revenue operations and finance teams inspect identical retention figures."
                ),
                "grounded_in": f"L4-90{(i % 6) + 1}",
            }
            for i in range(1, 11)
        ]
    return [
        {
            "question": f"How does step {i} of JCT 2016/2024 payment notice review work?",
            "answer": (
                f"Step {i} reviews interim payment applications, pay less notice windows, and HGCRA 1996 "
                "compliance strictly from your supplied contract documents before any paid work starts."
            ),
            "grounded_in": f"L4-90{(i % 6) + 1}",
        }
        for i in range(1, 11)
    ]


def _clean_jct_state() -> dict[str, Any]:
    return {
        "brief": {
            "main_keyword": "UK construction adjudication and JCT advisory",
            "brand_name": "Costs & Contracts",
            "site_base_url": "https://costsandcontracts.co.uk",
            "engagement_flow_rule": "Initial confidential enquiry and written fee proposal are free before any paid work.",
            "analysis_date": "2027-01-01",
            "source_text": "JCT 2016/2024 and HGCRA 1996 advisory only (no NEC). Quote-driven.",
            "include_faq_schema": True,
            "asset_manifest": {
                "L5-902-hero": {
                    "url": "https://cdn.costsandcontracts.co.uk/hero.webp",
                    "alt_text": "UK construction adjudication overview",
                    "width": 1200,
                    "height": 630,
                }
            },
        },
        "fields": {
            "L1-007": "https://costsandcontracts.co.uk",
            "L4-301": "UK Construction Adjudication | Costs & Contracts",
            "L4-302": (
                "Specialist UK construction adjudication and JCT 2016/2024 advisory under HGCRA 1996. "
                "Request a free confidential enquiry before paid work."
            ),
            "L4-303": "uk-construction-adjudication",
            "L3-904": {
                "headline": "UK Construction Adjudication & JCT Advisory",
                "subheadline": "Fixed-scope support for JCT 2016/2024 disputes and payment notices.",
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
            "L4-901": "## Part 01: Overview\n\nSpecialist UK construction adjudication advisory for contractors and employers.\n",
            "L4-902": (
                "## Part 02: Core Scope\n\n"
                "### Statutory Timetables Under HGCRA 1996\n\n"
                "Under HGCRA 1996, the statutory 7-day period applies to serving the Referral Notice after the Notice of Adjudication, "
                "whereas there is no statutory 7-day Response or Reply deadline because the adjudicator sets those directions. "
                "Under HGCRA s.108(2)(d), the referring party alone can consent to extending the 28-day decision by up to 14 days; "
                "extending beyond 14 days requires both parties' consent.\n"
            ),
            "L4-903": "## Part 03: Process & Engagement\n\n### Initial Confidential Enquiry\n\nSend your JCT contract documents for a free pre-quote review.\n",
            "L4-904": "## Part 04: Methodology & Pricing Criteria\n\n### Quote-Driven Tiers\n\nScope and complexity determine your written fee proposal.\n",
            "L4-905": "## Part 05: Pitfalls & Boundaries\n\n### Scope Limits\n\nAdvisory guidance only with no guaranteed outcome.\n",
            "L4-906": "## Part 06: Next Steps\n\n### Request Your Proposal\n\nSubmit your brief to receive a tailored written scope.\n",
            "L4-907": {"summary": "10 deep article-specific SEO FAQs.", "items": _make_10_faqs("jct")},
            "L4-910": {
                "json_ld": {
                    "@context": "https://schema.org",
                    "@graph": [
                        {"@type": "Organization", "@id": "https://costsandcontracts.co.uk/#organization", "name": "Costs & Contracts"},
                        {"@type": "WebPage", "@id": "https://costsandcontracts.co.uk/uk-construction-adjudication#webpage", "url": "https://costsandcontracts.co.uk/uk-construction-adjudication"},
                        {"@type": "Article", "@id": "https://costsandcontracts.co.uk/uk-construction-adjudication#article", "headline": "UK Construction Adjudication"},
                    ],
                }
            },
            "L5-902": {"items": [{"asset_id": "hero-1"}]},
        },
    }


def _clean_saas_state() -> dict[str, Any]:
    return {
        "brief": {
            "main_keyword": "B2B SaaS cohort analytics platform",
            "brand_name": "MetricsFlow",
            "site_base_url": "https://metricsflow.io",
            "engagement_flow_rule": "Free architecture walkthrough before any paid subscription.",
            "analysis_date": "2027-01-01",
            "include_faq_schema": True,
        },
        "fields": {
            "L1-007": "https://metricsflow.io",
            "L4-301": "B2B SaaS Cohort Analytics Platform | MetricsFlow",
            "L4-302": (
                "Unified retention cohorts, revenue attribution, and warehouse-native BI dashboards for B2B SaaS teams. "
                "Book a free architecture walkthrough."
            ),
            "L4-303": "b2b-saas-cohort-analytics",
            "L3-904": {
                "headline": "B2B SaaS Cohort Analytics Platform",
                "subheadline": "Real-time retention and revenue telemetry synced directly from your warehouse.",
                "primary_cta": "Book Free Walkthrough",
            },
            "L3-905": {
                "summary": "Predictable annual tiers with a guided onboarding plan.",
                "items": [
                    {"slot": "primary_outcome", "copy": "Warehouse-native cohort models deployed in week one."},
                    {"slot": "scope_boundary", "copy": "Read-only warehouse sync; zero production lock-in."},
                ],
                "risk_reversal_guarantee": "Cancel during pilot before annual billing activates.",
            },
            "L4-901": "## Part 01: Overview\n\nMetricsFlow gives B2B SaaS product and RevOps teams governed cohort analytics.\n",
            "L4-902": (
                "## Part 02: Core Capabilities\n\n"
                "### SLA & Trial Windows\n\n"
                "Our enterprise SLA includes a statutory 7-day response target for compliance exports, "
                "and extending the 28-day trial by 14 days requires both parties' consent in writing.\n"
            ),
            "L4-903": "## Part 03: Onboarding\n\n### Guided Setup\n\nSolutions engineers validate your event schema before rollout.\n",
            "L4-904": "## Part 04: Pricing Criteria\n\n### Event Volume Tiers\n\nPlans scale by tracked monthly active accounts and warehouse connectors.\n",
            "L4-905": "## Part 05: Governance\n\n### SOC 2 Controls\n\nRole-based permissions isolate sensitive revenue metrics.\n",
            "L4-906": "## Part 06: Next Steps\n\n### Schedule Your Walkthrough\n\nShare your stack details for a tailored pilot checklist.\n",
            "L4-907": {"summary": "10 deep article-specific SEO FAQs.", "items": _make_10_faqs("saas")},
            "L4-910": {
                "json_ld": {
                    "@context": "https://schema.org",
                    "@graph": [
                        {"@type": "Organization", "@id": "https://metricsflow.io/#organization", "name": "MetricsFlow"},
                        {"@type": "WebPage", "@id": "https://metricsflow.io/b2b-saas-cohort-analytics#webpage"},
                    ],
                }
            },
        },
    }


def _check_map(audit_result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["check"]: item for item in audit_result["fields"]["L6-501"]["items"]}


def test_cross_section_audit_passes_10_of_10_on_jct_and_saas_and_supports_b64() -> None:
    with _shims():
        for raw_state in (_clean_jct_state(), _clean_saas_state()):
            b64_payload = "b64:" + base64.b64encode(json.dumps(raw_state, ensure_ascii=False).encode("utf-8")).decode("ascii")
            node = _exec_node(
                "cross_section_audit_node.py",
                "CrossSectionAuditNode",
                upstream_data=None,
                upstream_state_json=b64_payload,
            )
            out = node.run_audit().data
            l6 = out["fields"]["L6-501"]
            assert l6["status"] == "PASS", l6
            assert l6["audit_verdict"] == "PASS"
            assert len(l6["items"]) == 10
            assert "(10/10 passed)" in l6["summary"]
            assert all(it["status"] == "PASS" for it in l6["items"])

        # Verify strict=False plain JSON fallback still parses raw control characters inside strings
        plain_with_raw_nl = '{"brief": {}, "fields": {"L4-301": "Title", "L4-302": "Desc", "L4-901": "Line1\nLine2", "L4-907": {"items": []}}}'
        node_plain = _exec_node(
            "cross_section_audit_node.py",
            "CrossSectionAuditNode",
            upstream_data=None,
            upstream_state_json=plain_with_raw_nl,
        )
        out_plain = node_plain.run_audit().data
        assert len(out_plain["fields"]["L6-501"]["items"]) == 10


def test_cross_section_audit_catches_checks_8_9_and_10() -> None:
    with _shims():
        # Check 8: unresolved {{row.L4-903}} template placeholder
        s8 = copy.deepcopy(_clean_jct_state())
        s8["fields"]["L4-904"] += "\nBased on {{row.L4-903}} context.\n"
        res8 = _exec_node("cross_section_audit_node.py", "CrossSectionAuditNode", upstream_data=_DataShim(s8)).run_audit().data
        cmap8 = _check_map(res8)
        assert res8["fields"]["L6-501"]["status"] == "FAIL"
        assert cmap8["no_template_placeholders"]["status"] == "FAIL"
        assert "{{row.L4-903}}" in cmap8["no_template_placeholders"]["detail"]

        # Check 9a: leaked internal column ID L4-901 in prose (while grounded_in metadata key is ignored!)
        s9_id = copy.deepcopy(_clean_jct_state())
        s9_id["fields"]["L4-907"]["items"][0]["answer"] += " See L4-901 for full details."
        res9_id = _exec_node("cross_section_audit_node.py", "CrossSectionAuditNode", upstream_data=_DataShim(s9_id)).run_audit().data
        cmap9_id = _check_map(res9_id)
        assert cmap9_id["no_internal_field_id_or_jargon_leaks"]["status"] == "FAIL"
        assert "L4-901" in cmap9_id["no_internal_field_id_or_jargon_leaks"]["detail"]

        # Check 9b: leaked "SEO FAQs" / "grounded in Parts 01–06" in user-facing prose
        s9_jargon = copy.deepcopy(_clean_jct_state())
        s9_jargon["fields"]["L4-906"] += "\nReview our SEO FAQs grounded in Parts 01\u201306 below.\n"
        res9_jargon = _exec_node("cross_section_audit_node.py", "CrossSectionAuditNode", upstream_data=_DataShim(s9_jargon)).run_audit().data
        cmap9_jargon = _check_map(res9_jargon)
        assert cmap9_jargon["no_internal_field_id_or_jargon_leaks"]["status"] == "FAIL"
        assert "SEO FAQs" in cmap9_jargon["no_internal_field_id_or_jargon_leaks"]["detail"]

        # Check 10a: HGCRA statutory 7-day Response/Reply misstatement
        s10_7day = copy.deepcopy(_clean_jct_state())
        s10_7day["fields"]["L4-903"] += "\nUnder HGCRA 1996, the statutory 7-day Response and Reply deadlines apply.\n"
        res10_7day = _exec_node("cross_section_audit_node.py", "CrossSectionAuditNode", upstream_data=_DataShim(s10_7day)).run_audit().data
        assert _check_map(res10_7day)["factual_statutory_and_boilerplate_clean"]["status"] == "FAIL"

        # Check 10b: HGCRA 14-day extension requiring both parties' consent
        s10_14day = copy.deepcopy(_clean_jct_state())
        s10_14day["fields"]["L4-905"] += "\nExtending the 28-day adjudication decision by 14 days requires both parties' consent.\n"
        res10_14day = _exec_node("cross_section_audit_node.py", "CrossSectionAuditNode", upstream_data=_DataShim(s10_14day)).run_audit().data
        assert _check_map(res10_14day)["factual_statutory_and_boilerplate_clean"]["status"] == "FAIL"

        # Check 10c: 8+ word phrase repeated >= 4x in a single field (3x passes, 4x fails)
        phrase = "our specialist construction adjudication team prepares fixed scope proposals"
        s10_3x = copy.deepcopy(_clean_jct_state())
        s10_3x["fields"]["L4-901"] += "\n" + ". ".join([phrase] * 3) + ".\n"
        res10_3x = _exec_node("cross_section_audit_node.py", "CrossSectionAuditNode", upstream_data=_DataShim(s10_3x)).run_audit().data
        assert _check_map(res10_3x)["factual_statutory_and_boilerplate_clean"]["status"] == "PASS"

        s10_4x = copy.deepcopy(_clean_jct_state())
        s10_4x["fields"]["L4-901"] += "\n" + ". ".join([phrase] * 4) + ".\n"
        res10_4x = _exec_node("cross_section_audit_node.py", "CrossSectionAuditNode", upstream_data=_DataShim(s10_4x)).run_audit().data
        assert _check_map(res10_4x)["factual_statutory_and_boilerplate_clean"]["status"] == "FAIL"
        assert "VAL_BOILERPLATE_REPETITION" in _check_map(res10_4x)["factual_statutory_and_boilerplate_clean"]["detail"]


def test_html5_render_node_hero_image_object_and_auditor_parity() -> None:
    with _shims():
        # 1. With L5-902-hero manifest URL -> emits ImageObject + links WebPage & Article
        state_img = copy.deepcopy(_clean_jct_state())
        out_img = _exec_node("html5_render_node.py", "HTML5RenderNode", upstream_data=_DataShim(state_img)).render_page().data
        ld_img = out_img["rendered"]["json_ld"]
        assert count_null_values(ld_img) == 0
        assert validate_json_ld_graph(ld_img)["passed"] is True
        img_id = "https://costsandcontracts.co.uk/uk-construction-adjudication#primaryimage"
        img_nodes = [n for n in ld_img["@graph"] if n.get("@type") == "ImageObject"]
        assert img_nodes == [{"@type": "ImageObject", "@id": img_id, "url": "https://cdn.costsandcontracts.co.uk/hero.webp"}]
        for ntype in ("WebPage", "Article"):
            node = next(n for n in ld_img["@graph"] if n.get("@type") == ntype)
            assert node["primaryImageOfPage"] == {"@id": img_id}
            assert node["image"] == {"@id": img_id}

        # 2. Blank hero_image_url -> zero ImageObject and zero nulls
        state_blank = copy.deepcopy(_clean_jct_state())
        state_blank["brief"]["asset_manifest"] = {}
        state_blank["fields"]["L4-910"]["json_ld"]["@graph"][1]["primaryImageOfPage"] = None
        out_blank = _exec_node("html5_render_node.py", "HTML5RenderNode", upstream_data=_DataShim(state_blank)).render_page().data
        ld_blank = out_blank["rendered"]["json_ld"]
        assert count_null_values(ld_blank) == 0
        assert not any(n.get("@type") == "ImageObject" for n in ld_blank["@graph"])
        wp_blank = next(n for n in ld_blank["@graph"] if n.get("@type") == "WebPage")
        assert "primaryImageOfPage" not in wp_blank
        assert "image" not in wp_blank

        # 3. Unresolved {{row.L4-903}} in rendered prose is NOT stripped and fails standalone _audit_html
        state_tpl = copy.deepcopy(_clean_jct_state())
        state_tpl["fields"]["L4-904"] += "\nBroken token {{row.L4-903}} leaked.\n"
        out_tpl = _exec_node("html5_render_node.py", "HTML5RenderNode", upstream_data=_DataShim(state_tpl)).render_page().data
        assert "{{row.L4-903}}" in out_tpl["rendered"]["html"]
        assert out_tpl["html_audit"]["passed"] is False
        assert out_tpl["html_audit"]["unresolved_template_tokens"] == ["{{row.L4-903}}"]

        # 4. Standalone _audit_html catches duplicate_ids, broken_fragment_links, leaked_field_ids, {{row.*}}, and SERP warnings
        mod = _load_node_module("html5_render_node.py")
        audit_fn = mod["_audit_html"]
        base_ld = '{"@context":"https://schema.org","@graph":[{"@type":"WebPage","@id":"https://metricsflow.io/guide#webpage"}]}'
        bad_html = (
            "<!DOCTYPE html><html><head>"
            "<title>An Extraordinarily Long SaaS Analytics Guide Title That Exceeds Sixty Characters Easily</title>"
            '<meta name="description" content="Too short.">'
            '<meta property="og:title" content="Guide">'
            '<meta property="og:description" content="Desc">'
            '<meta name="twitter:card" content="summary_large_image">'
            '<link rel="canonical" href="https://metricsflow.io/guide">'
            f'<script type="application/ld+json">{base_ld}</script>'
            "</head><body>"
            '<h1 id="top">Analytics Guide</h1>'
            '<nav><a href="#top">Top</a><a href="#missing-anchor">Broken</a></nav>'
            '<section id="dup-sec"><h2 id="dup-sec">Duplicate</h2>'
            "<p>Leaked L4-902 and {{row.summary}} in body.</p></section>"
            "</body></html>"
        )
        aud = audit_fn(bad_html)
        assert aud["passed"] is False
        assert "dup-sec" in aud["seen_ids"] and "top" in aud["seen_ids"]
        assert aud["duplicate_ids"] == ["dup-sec"]
        assert aud["broken_fragment_links"] == ["missing-anchor"]
        assert aud["leaked_field_ids"] == ["L4-902"]
        assert aud["unresolved_template_tokens"] == ["{{row.summary}}"]
        assert any("60" in w for w in aud["warnings"])
        assert any("120-160" in w for w in aud["warnings"])

        # SERP length warnings alone do NOT fail the audit
        warn_only_html = (
            "<!DOCTYPE html><html><head>"
            "<title>A Title That Is Slightly Over Sixty Characters For Testing SERP Warning</title>"
            '<meta name="description" content="Short meta description under 120 chars.">'
            '<meta property="og:title" content="Guide">'
            '<meta property="og:description" content="Desc">'
            '<meta name="twitter:card" content="summary_large_image">'
            '<link rel="canonical" href="https://metricsflow.io/guide">'
            f'<script type="application/ld+json">{base_ld}</script>'
            "</head><body>"
            '<h1 id="top">Analytics Guide</h1>'
            '<nav><a href="#overview">Overview</a></nav>'
            '<section id="overview"><h2>Overview</h2><p>Clean B2B SaaS copy.</p></section>'
            "</body></html>"
        )
        aud_warn = audit_fn(warn_only_html)
        assert aud_warn["passed"] is True
        assert aud_warn["issues"] == []
        assert len(aud_warn["warnings"]) == 2


def test_html5_renderer_deduplicates_offer_stack_and_preserves_hero_image() -> None:
    offer_with_dupes = {
        "summary": "Quote-driven fixed-scope proposal before any paid work.",
        "core_offer": "Quote-driven fixed-scope proposal before any paid work.",
        "pricing_framing": "Three transparent fixed-scope tiers.",
        "value_anchors": [
            "Three transparent fixed-scope tiers.",
            {"title": "Contract Audit", "description": "Written fee proposal across three tiers."},
            {"title": "Duplicate Anchor", "description": "Written fee proposal across three tiers."},
        ],
        "items": [
            {"slot": "primary_outcome", "copy": "Written fee proposal across three tiers."},
            {"slot": "primary_cta", "copy": "Request Free Initial Enquiry"},
            {"slot": "timeline", "copy": "Rapid initial turnaround after document intake."},
            {"slot": "scope_boundary", "copy": "Quote-driven fixed-scope proposal before any paid work."},
        ],
        "risk_reversal_guarantee": "No charge before you approve a written fee proposal.",
    }
    offer_md, guarantee = _format_offer_stack(offer_with_dupes)
    assert guarantee == "No charge before you approve a written fee proposal."
    assert offer_md.count("Quote-driven fixed-scope proposal before any paid work.") == 1
    assert offer_md.count("Three transparent fixed-scope tiers.") == 1
    assert offer_md.count("Written fee proposal across three tiers.") == 1
    assert "Rapid initial turnaround after document intake." in offer_md
    assert "primary_cta" not in offer_md

    # Verify full render_deliverable keeps hero_image_url linking, zero nulls, and clean audit
    state = _clean_jct_state()
    state["fields"]["L3-905"] = offer_with_dupes
    res = render_deliverable(
        state["fields"],
        site_base_url="https://costsandcontracts.co.uk",
        analysis_date="2027-01-01",
        asset_manifest=state["brief"]["asset_manifest"],
        include_faq_schema=True,
        brand_name="Costs & Contracts",
    )
    assert 'class="cta-button" href="#request-review"' in res["html"]
    assert 'class="enquiry-form"' in res["html"]
    assert res["html"].count("Written fee proposal across three tiers.") == 1
    img_id = "https://costsandcontracts.co.uk/uk-construction-adjudication#primaryimage"
    wp = next(n for n in res["json_ld"]["@graph"] if n.get("@type") == "WebPage")
    assert wp["primaryImageOfPage"] == {"@id": img_id}
    assert count_null_values(res["json_ld"]) == 0
    aud = audit_html_deliverable(res["html"], res["markdown"])
    assert aud["passed"] is True, aud["issues"]
