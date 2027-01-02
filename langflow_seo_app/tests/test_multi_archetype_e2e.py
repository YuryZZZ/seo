"""Multi-archetype E2E tests across all 4 canonical + 2 custom webpage kinds."""
from __future__ import annotations

import ast
import base64
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.run_flows import _DataShim, _shims, run_all_flows
from langflow_seo_app.shared.column_registry import ACTIVE_FIELD_ORDER, resolve_webpage_kind
from langflow_seo_app.shared.excel_exporter import read_xlsx_rows
from langflow_seo_app.shared.html5_renderer import render_deliverable
from langflow_seo_app.shared.html_seo_auditor import audit_html_deliverable
from langflow_seo_app.shared.schema_2026 import count_null_values, validate_json_ld_graph

NODES_DIR = REPO_ROOT / "langflow_seo_app" / "nodes"


def _load_standalone_node(filename: str) -> dict[str, Any]:
    code = (NODES_DIR / filename).read_text(encoding="utf-8")
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("langflow_seo_app"):
            raise AssertionError(f"{filename} must remain standalone (found import from {node.module})")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("langflow_seo_app"):
                    raise AssertionError(f"{filename} must remain standalone (found import {alias.name})")
    ns: dict[str, Any] = {}
    exec(compile(code, str(NODES_DIR / filename), "exec"), ns)
    return ns


def _run_standalone_audit(state: dict[str, Any], *, use_b64: bool = True) -> dict[str, Any]:
    with _shims():
        ns = _load_standalone_node("cross_section_audit_node.py")
        inst = ns["CrossSectionAuditNode"]()
        if use_b64:
            payload = "b64:" + base64.b64encode(json.dumps(state, ensure_ascii=False).encode("utf-8")).decode("ascii")
            inst.upstream_data = None
            inst.upstream_state_json = payload
        else:
            inst.upstream_data = _DataShim(state)
            inst.upstream_state_json = ""
        return dict(inst.run_audit().data)


def _run_standalone_render(state: dict[str, Any]) -> dict[str, Any]:
    with _shims():
        ns = _load_standalone_node("html5_render_node.py")
        inst = ns["HTML5RenderNode"]()
        inst.upstream_data = _DataShim(state)
        return dict(inst.render_page().data)


_ARCHETYPE_CASES: list[dict[str, Any]] = [
    {
        "case_id": "main_service_hvac",
        "expected_archetype": "main_service_page",
        "intake": {
            "webpage_kind": "Main Service & Pricing Page",
            "keyword": "commercial hvac maintenance and facilities",
            "location": "United Kingdom",
            "site_base_url": "https://apexfacilities.co.uk",
            "brand_name": "Apex Facilities",
            "site_description": (
                "Preventive commercial HVAC maintenance, chiller servicing, and planned facilities engineering "
                "across multi-site UK offices and warehouses."
            ),
            "topic": "planned preventive maintenance, F-Gas compliance, emergency callouts, SLA tiers",
            "desired_outcome": "request a free site survey and written maintenance proposal",
            "source_text": (
                "Commercial HVAC and mechanical facilities management for warehouses, hospitals, and offices. "
                "Quote-driven annual maintenance contracts tailored by plant count and response SLA."
            ),
            "engagement_flow_rule": "Initial site survey and written maintenance proposal are provided free of charge before any paid work begins.",
            "analysis_date": "2027-01-02",
            "include_faq_schema": True,
        },
        "has_hero_asset": False,
        "has_form_action": False,
        "expect_faq_schema": True,
        "no_legal_terms": True,
        "check_acronyms": False,
    },
    {
        "case_id": "landing_page_saas_pricing",
        "expected_archetype": "landing_page_sales",
        "intake": {
            "webpage_kind": "SaaS Pricing & Comparison Landing Page",
            "keyword": "b2b analytics saas pricing plans",
            "location": "United Kingdom",
            "site_base_url": "https://pulsemetrics.io",
            "brand_name": "PulseMetrics",
            "site_description": (
                "Self-serve B2B product and revenue analytics SaaS with warehouse-native SQL sync, "
                "transparent £49/mo Starter and £149/mo Growth pricing tiers."
            ),
            "topic": "Starter £49/mo tier, Growth £149/mo tier, cohort retention, CRM attribution",
            "desired_outcome": "start a guided product trial and pricing comparison",
            "source_text": (
                "Published B2B SaaS plans: Starter at £49/mo (up to 50k monthly events) and Growth at £149/mo "
                "(up to 500k monthly events, SQL warehouse sync, and CRM attribution). Annual billing saves 15%."
            ),
            "form_action_url": "https://pulsemetrics.io/api/pricing-demo",
            "asset_manifest_json": json.dumps(
                {
                    "L5-902-hero": {
                        "url": "https://cdn.pulsemetrics.io/assets/saas-pricing-hero.webp",
                        "alt_text": "PulseMetrics B2B analytics SaaS pricing and cohort dashboard",
                        "width": 1200,
                        "height": 630,
                    }
                }
            ),
            "engagement_flow_rule": "Free 14-day sandbox walkthrough and plan comparison before any paid subscription.",
            "analysis_date": "2027-01-02",
            "include_faq_schema": True,
        },
        "has_hero_asset": True,
        "has_form_action": True,
        "expect_faq_schema": True,
        "no_legal_terms": True,
        "check_acronyms": False,
    },
    {
        "case_id": "informational_blog_postgres",
        "expected_archetype": "informational_blog",
        "intake": {
            "webpage_kind": "Informational Technical Guide / Blog",
            "keyword": "postgresql query tuning guide",
            "location": "Global",
            "site_base_url": "https://dataforge.dev",
            "brand_name": "DataForge",
            "site_description": (
                "Deep engineering guide to PostgreSQL query tuning, B-tree and GIN index design, "
                "EXPLAIN ANALYZE execution plans, and vacuum autovacuum thresholds."
            ),
            "topic": "EXPLAIN ANALYZE, composite B-tree indexes, GIN JSONB indexing, connection pooling",
            "desired_outcome": "bookmark the guide and request an architecture review",
            "source_text": (
                "Practical PostgreSQL 16/17 query tuning checklist covering sequential scan elimination, "
                "covering indexes (INCLUDE), work_mem sizing, and pg_stat_statements diagnostics."
            ),
            "engagement_flow_rule": "Free initial schema diagnostic note before any paid database advisory engagement.",
            "analysis_date": "2027-01-02",
            "include_faq_schema": True,
        },
        "has_hero_asset": False,
        "has_form_action": False,
        "expect_faq_schema": True,
        "no_legal_terms": True,
        "check_acronyms": False,
    },
    {
        "case_id": "technical_deep_dive_api",
        "expected_archetype": "technical_deep_dive",
        "intake": {
            "webpage_kind": "API / Architecture Technical Deep Dive",
            "keyword": "api sql crm sync architecture for us",
            "location": "United Kingdom",
            "site_base_url": "https://syncmesh.io",
            "brand_name": "SyncMesh",
            "site_description": (
                "Event-driven api, sql, and crm synchronization architecture built for distributed "
                "engineering teams. Contact us for throughput benchmarks and schema specifications."
            ),
            "topic": "REST API webhooks, idempotent SQL upserts, bidirectional CRM sync, backpressure",
            "desired_outcome": "contact us for an architecture specification review",
            "source_text": (
                "Technical specification for bidirectional api ingestion into sql warehouses and crm records. "
                "Teams trust us to guarantee at-least-once delivery with deterministic deduplication."
            ),
            "engagement_flow_rule": "Contact us for a free architecture specification review before any paid implementation.",
            "analysis_date": "2027-01-02",
            "include_faq_schema": True,
        },
        "has_hero_asset": False,
        "has_form_action": False,
        "expect_faq_schema": True,
        "no_legal_terms": True,
        "check_acronyms": True,
    },
    {
        "case_id": "custom_hybrid_whitepaper_pricing",
        "expected_archetype": "landing_page_sales",
        "intake": {
            "webpage_kind": "Enterprise Security Whitepaper & Pricing Hub",
            "keyword": "zero trust security whitepaper pricing",
            "location": "United Kingdom",
            "site_base_url": "https://vaultgrid.io",
            "brand_name": "VaultGrid",
            "site_description": (
                "Enterprise zero-trust IAM architecture whitepaper paired with transparent deployment "
                "tier framing for regulated UK financial institutions."
            ),
            "topic": "SOC 2 Type II, hardware mTLS, GDPR residency, enterprise tier sizing",
            "desired_outcome": "download the security whitepaper and request a custom pricing tier",
            "source_text": (
                "Zero-trust control plane architecture with mTLS workload identity, customer-managed KMS keys, "
                "and quote-driven enterprise licensing by cluster node count."
            ),
            "engagement_flow_rule": "Free security architecture review and licensing brief before any paid rollout.",
            "analysis_date": "2027-01-02",
            "include_faq_schema": True,
        },
        "has_hero_asset": False,
        "has_form_action": False,
        "expect_faq_schema": True,
        "no_legal_terms": True,
        "check_acronyms": False,
    },
    {
        "case_id": "custom_regional_case_study_rfq",
        "expected_archetype": "landing_page_sales",
        "intake": {
            "webpage_kind": "Regional Case Study & RFQ Landing Page",
            "keyword": "midlands cold storage retrofit rfq",
            "location": "Midlands, United Kingdom",
            "site_base_url": "https://northbridgecold.co.uk",
            "brand_name": "NorthBridge",
            "site_description": (
                "Midlands regional cold-chain warehouse refrigeration retrofit case study and RFQ intake "
                "delivering 28% energy reduction across multi-zone logistics hubs."
            ),
            "topic": "CO2 transcritical chillers, Midlands warehouse retrofit, RFQ specification, ROI payback",
            "desired_outcome": "submit a regional RFQ for a free energy baseline survey",
            "source_text": (
                "Measured 28% kWh reduction across a 14,000 sqm Midlands cold-storage depot following CO2 rack "
                "modernization and automated defrost scheduling. Quote-driven turnkey RFQ."
            ),
            "engagement_flow_rule": "Free baseline energy survey and RFQ budget estimate before any paid engineering work.",
            "analysis_date": "2027-01-02",
            "include_faq_schema": True,
        },
        "has_hero_asset": False,
        "has_form_action": False,
        "expect_faq_schema": True,
        "no_legal_terms": True,
        "check_acronyms": False,
    },
]


def test_resolve_webpage_kind_all_4_canonical_and_2_custom_archetypes() -> None:
    expected = {
        "Main Service & Pricing Page": "main_service_page",
        "main_service_page": "main_service_page",
        "SaaS Pricing & Comparison Landing Page": "landing_page_sales",
        "landing_page_sales": "landing_page_sales",
        "Informational Technical Guide / Blog": "informational_blog",
        "informational_blog": "informational_blog",
        "API / Architecture Technical Deep Dive": "technical_deep_dive",
        "technical_deep_dive": "technical_deep_dive",
        "Enterprise Security Whitepaper & Pricing Hub": "landing_page_sales",
        "Regional Case Study & RFQ Landing Page": "landing_page_sales",
    }
    for raw_kind, expected_arch in expected.items():
        res = resolve_webpage_kind(raw_kind)
        assert res["webpage_kind"] == raw_kind
        assert res["canonical_archetype"] == expected_arch, f"{raw_kind} mapped to {res['canonical_archetype']}"
        assert expected_arch in res["adaptation_rules"]


@pytest.mark.parametrize("case", _ARCHETYPE_CASES, ids=[c["case_id"] for c in _ARCHETYPE_CASES])
def test_multi_archetype_full_10_flow_and_standalone_nodes_e2e(
    case: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _forbid_network(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Offline dry-run with use_langfuse_prompts=False must not make HTTP calls")

    monkeypatch.setattr("urllib.request.urlopen", _forbid_network)

    intake = case["intake"]
    resolved = resolve_webpage_kind(intake["webpage_kind"])
    assert resolved["canonical_archetype"] == case["expected_archetype"]

    out_dir = tmp_path / case["case_id"]
    summary = run_all_flows(
        intake,
        out_dir,
        live=False,
        use_langfuse_prompts=False,
    )

    assert summary["live"] is False
    assert summary["prompt_sources"] == {}
    assert summary["columns_total"] == 60
    assert summary["columns_filled"] == 60
    assert summary["empty_columns"] == []
    assert summary["faq_count"] == 10
    assert summary["faq_validation_issues"] == []

    # L6-501 cross-section audit from full 10-flow run
    l6_501 = summary["l6_501"]
    assert l6_501["status"] == "PASS", l6_501
    assert l6_501["audit_verdict"] == "PASS"
    assert "(10/10 passed)" in l6_501["summary"]
    assert [c for c in l6_501["items"] if c["status"] == "FAIL"] == []

    # L6-502 publish gate
    assert summary["l6_502"]["publish_status"] == "AWAITING_HUMAN_REVIEW"

    # Shared HTML & JSON-LD checks from run_all_flows
    shared_audit = summary["html_audit"]
    assert shared_audit["passed"] is True, shared_audit["issues"]
    assert shared_audit["duplicate_ids"] == []
    assert shared_audit["broken_fragment_links"] == []
    assert shared_audit["leaked_field_ids"] == []
    assert shared_audit["json_ld_null_values"] == 0
    assert shared_audit["ssr_token_parity"] >= 0.99

    schema_val = summary["schema_validation"]
    assert schema_val["passed"] is True, schema_val["issues"]
    assert schema_val["null_value_count"] == 0
    assert schema_val["has_faq_page"] is case["expect_faq_schema"]

    # 63-column Excel verification (2 rows x 63 cols, 60/60 filled)
    xlsx_rows = read_xlsx_rows((out_dir / "webpage_63col.xlsx").read_bytes())
    assert len(xlsx_rows) == 2
    assert len(xlsx_rows[0]) == 63
    assert len(xlsx_rows[1]) == 63
    assert xlsx_rows[0][:60] == list(ACTIVE_FIELD_ORDER)
    assert sum(1 for cell in xlsx_rows[1][:60] if str(cell).strip() != "") == 60

    # Standalone CrossSectionAuditNode (10/10) + HTML5RenderNode on persisted state
    final_fields = json.loads((out_dir / "10_expansion_and_repurposing.out.json").read_text(encoding="utf-8"))
    brief = final_fields["L1-000"]
    standalone_input = {"brief": brief, "fields": final_fields}

    audited_state = _run_standalone_audit(standalone_input, use_b64=True)
    sa_l6 = audited_state["fields"]["L6-501"]
    assert sa_l6["status"] == "PASS", sa_l6
    assert "(10/10 passed)" in sa_l6["summary"]
    assert [c for c in sa_l6["items"] if c["status"] == "FAIL"] == []

    rendered_state = _run_standalone_render(audited_state)
    sa_audit = rendered_state["html_audit"]
    assert sa_audit["passed"] is True, sa_audit["issues"]
    assert sa_audit["duplicate_ids"] == []
    assert sa_audit["broken_fragment_links"] == []
    assert sa_audit["leaked_field_ids"] == []
    assert sa_audit["unresolved_template_tokens"] == []
    assert sa_audit["json_ld_null_values"] == 0
    assert sa_audit["ssr_token_parity"] >= 0.99

    sa_ld = rendered_state["rendered"]["json_ld"]
    assert count_null_values(sa_ld) == 0
    assert validate_json_ld_graph(sa_ld, allow_faq_schema=case["expect_faq_schema"])["passed"] is True

    article_html = (out_dir / "article.html").read_text(encoding="utf-8")
    article_md = (out_dir / "article.md").read_text(encoding="utf-8")
    sa_html = rendered_state["rendered"]["html"]

    if case["no_legal_terms"]:
        for forbidden in ("HGCRA", "JCT 2016", "NEC4", "adjudication"):
            assert forbidden.lower() not in article_html.lower()
            assert forbidden.lower() not in article_md.lower()

    if case["has_hero_asset"]:
        hero_url = "https://cdn.pulsemetrics.io/assets/saas-pricing-hero.webp"
        assert f'<img src="{hero_url}"' in article_html
        assert f'<img src="{hero_url}"' in sa_html
        for ld_doc in (json.loads((out_dir / "schema_graph.json").read_text(encoding="utf-8")), sa_ld):
            graph = ld_doc["@graph"]
            img_nodes = [n for n in graph if n.get("@type") == "ImageObject"]
            assert len(img_nodes) == 1
            assert img_nodes[0]["url"] == hero_url
            img_id = img_nodes[0]["@id"]
            for ntype in ("WebPage", "Article"):
                node = next(n for n in graph if n.get("@type") == ntype)
                assert node["primaryImageOfPage"] == {"@id": img_id}
                assert node["image"] == {"@id": img_id}

    if case["has_form_action"]:
        expected_action = f'action="{intake["form_action_url"]}"'
        assert expected_action in article_html
        assert expected_action in sa_html
        assert 'data-endpoint-status="connect-cms-form-endpoint"' not in article_html

    if case["expect_faq_schema"]:
        assert sa_audit["faq_details_count"] == 10
        assert any(n.get("@type") == "FAQPage" and len(n.get("mainEntity") or []) == 10 for n in sa_ld["@graph"])

    if case["check_acronyms"]:
        for tok in ("API", "SQL", "CRM"):
            assert re.search(rf"\b{tok}\b", article_html)
            assert re.search(rf"\b{tok}\b", sa_html)
        assert not re.search(r"\b(?:contact|reach|trust|for)\s+US\b", article_html)
        assert not re.search(r"\b(?:contact|reach|trust|for)\s+US\b", sa_html)
        assert "for us" in article_html.lower() or "contact us" in article_html.lower()


def _base_rich_state(
    *,
    webpage_kind: str,
    brand_name: str,
    site_base_url: str,
    slug: str,
    title: str,
    description: str,
    parts: dict[str, str],
    brief_extra: dict[str, Any] | None = None,
    cta_label: str = "Request Free Review",
) -> dict[str, Any]:
    canonical = f"{site_base_url.rstrip('/')}/{slug}"
    brief = {
        "webpage_kind": webpage_kind,
        "content_type_profile": resolve_webpage_kind(webpage_kind)["canonical_archetype"],
        "main_keyword": title,
        "brand_name": brand_name,
        "site_base_url": site_base_url,
        "analysis_date": "2027-01-02",
        "engagement_flow_rule": "Free initial consultation before any paid commitment.",
        "include_faq_schema": True,
    }
    if brief_extra:
        brief.update(brief_extra)
    faqs = [
        {
            "question": f"How does step {i} of {brand_name} workflow operate in production?",
            "answer": (
                f"Step {i} documents exact technical and operational criteria drawn directly from our "
                "published architecture and governance scope before any paid commitment begins."
            ),
            "grounded_in": f"L4-90{(i % 6) + 1}",
        }
        for i in range(1, 11)
    ]
    fields: dict[str, Any] = {
        "L1-000": brief,
        "L1-007": site_base_url,
        "L4-301": title,
        "L4-302": description,
        "L4-303": slug,
        "L3-904": {"headline": title, "subheadline": description, "primary_cta": cta_label},
        "L3-905": {
            "summary": "Clear scope and predictable onboarding.",
            "items": [
                {"slot": "primary_outcome", "copy": "Documented implementation plan with clear SLA targets."},
                {"slot": "scope_boundary", "copy": "Explicitly scoped to brief deliverables."},
            ],
            "risk_reversal_guarantee": "No billing until written scope approval.",
        },
        **parts,
        "L4-907": {"summary": "10 deep grounded FAQs.", "items": faqs},
        "L4-910": {
            "json_ld": {
                "@context": "https://schema.org",
                "@graph": [
                    {"@type": "Organization", "@id": f"{site_base_url.rstrip('/')}/#organization", "name": brand_name},
                    {"@type": "WebPage", "@id": f"{canonical}#webpage", "url": canonical},
                    {"@type": "Article", "@id": f"{canonical}#article", "headline": title},
                ],
            }
        },
        "L5-902": {"items": [{"asset_id": "hero-1"}]},
    }
    return {"brief": brief, "fields": fields}


def test_archetype_domain_specific_prose_grounding_and_rendering() -> None:
    # 1. Commercial HVAC (non-legal) with 7-day / 14-day SLA terms must pass 10/10 with zero HGCRA false positives
    hvac_state = _base_rich_state(
        webpage_kind="Main Service & Pricing Page",
        brand_name="Apex Facilities",
        site_base_url="https://apexfacilities.co.uk",
        slug="commercial-hvac-maintenance",
        title="Commercial HVAC Maintenance | Apex Facilities",
        description=(
            "Planned preventive commercial HVAC maintenance, F-Gas compliance, and 24/7 plant engineering "
            "for UK warehouses and commercial estates."
        ),
        parts={
            "L4-901": "## Part 01: Overview\n\nApex Facilities maintains industrial chillers, air-handling units, and BMS controls across the UK.\n",
            "L4-902": (
                "## Part 02: SLA Windows\n\n"
                "Our service desk guarantees a statutory 7-day response report for F-Gas logbooks, and extending a "
                "28-day shutdown window by 14 days requires both parties' consent in writing.\n"
            ),
            "L4-903": "## Part 03: Survey Process\n\nEngineers audit plant rooms and valve tags during the free site walk.\n",
            "L4-904": "## Part 04: Maintenance Tiers\n\nAnnual agreements are quoted strictly by asset count and response tier.\n",
            "L4-905": "## Part 05: Exclusions\n\nCrane hire and structural roof penetrations are quoted separately if required.\n",
            "L4-906": "## Part 06: Next Steps\n\nBook your free mechanical survey to receive a site asset schedule.\n",
        },
    )
    hvac_audited = _run_standalone_audit(hvac_state)
    assert hvac_audited["fields"]["L6-501"]["status"] == "PASS"
    assert "(10/10 passed)" in hvac_audited["fields"]["L6-501"]["summary"]
    hvac_rendered = _run_standalone_render(hvac_audited)
    assert hvac_rendered["html_audit"]["passed"] is True, hvac_rendered["html_audit"]["issues"]

    # 2. SaaS Pricing with £49/mo & £149/mo in BOTH brief and L4-904 + form_action_url + hero image manifest
    saas_state = _base_rich_state(
        webpage_kind="SaaS Pricing & Comparison Landing Page",
        brand_name="PulseMetrics",
        site_base_url="https://pulsemetrics.io",
        slug="saas-pricing",
        title="B2B Analytics SaaS Pricing | PulseMetrics",
        description=(
            "Compare PulseMetrics Starter (£49/mo) and Growth (£149/mo) B2B SaaS analytics tiers with "
            "warehouse-native SQL sync and CRM attribution."
        ),
        parts={
            "L4-901": "## Part 01: Overview\n\nPulseMetrics turns warehouse events into board-ready SaaS cohort reporting.\n",
            "L4-902": "## Part 02: Feature Comparison\n\nStarter includes funnel analytics while Growth adds multi-touch CRM attribution.\n",
            "L4-903": "## Part 03: Guided Onboarding\n\nConnect BigQuery, Snowflake, or PostgreSQL in under fifteen minutes.\n",
            "L4-904": (
                "## Part 04: Transparent Tier Pricing\n\n"
                "### Starter (£49/mo) vs Growth (£149/mo)\n\n"
                "Starter is priced at £49/mo for up to 50,000 monthly events, while Growth at £149/mo unlocks "
                "500,000 events, SQL warehouse sync, and CRM attribution.\n"
            ),
            "L4-905": "## Part 05: Billing Safeguards\n\nSoft usage alerts notify teams before any tier upgrade applies.\n",
            "L4-906": "## Part 06: Start Your Trial\n\nSubmit the pricing demo form to provision a sandbox workspace.\n",
        },
        brief_extra={
            "source_text": "Starter at £49/mo and Growth at £149/mo with annual discount.",
            "form_action_url": "https://pulsemetrics.io/api/pricing-demo",
            "asset_manifest": {
                "L5-902-hero": {
                    "url": "https://cdn.pulsemetrics.io/assets/saas-pricing-hero.webp",
                    "alt_text": "PulseMetrics SaaS pricing comparison",
                    "width": 1200,
                    "height": 630,
                }
            },
        },
    )
    saas_audited = _run_standalone_audit(saas_state)
    saas_checks = {c["check"]: c for c in saas_audited["fields"]["L6-501"]["items"]}
    assert saas_checks["factual_grounding_no_fake_rates"]["status"] == "PASS"
    assert saas_audited["fields"]["L6-501"]["status"] == "PASS"

    # Negative control: identical L4-904 £49/mo WITHOUT brief pricing MUST fail factual_grounding_no_fake_rates
    saas_no_price_brief = copy.deepcopy(saas_state)
    saas_no_price_brief["brief"]["source_text"] = "Quote-driven enterprise plans only."
    saas_no_price_brief["brief"]["main_keyword"] = "B2B Analytics SaaS"
    saas_no_price_brief["fields"]["L4-302"] = "Enterprise B2B analytics platform with warehouse-native SQL sync and CRM attribution."
    saas_no_price_brief["fields"]["L1-000"] = saas_no_price_brief["brief"]
    saas_bad_audited = _run_standalone_audit(saas_no_price_brief)
    bad_checks = {c["check"]: c for c in saas_bad_audited["fields"]["L6-501"]["items"]}
    assert bad_checks["factual_grounding_no_fake_rates"]["status"] == "FAIL"

    saas_rendered = _run_standalone_render(saas_audited)
    assert saas_rendered["html_audit"]["passed"] is True, saas_rendered["html_audit"]["issues"]
    assert saas_rendered["html_audit"]["ssr_token_parity"] >= 0.99
    assert 'action="https://pulsemetrics.io/api/pricing-demo"' in saas_rendered["rendered"]["html"]
    saas_graph = saas_rendered["rendered"]["json_ld"]["@graph"]
    img_node = next(n for n in saas_graph if n.get("@type") == "ImageObject")
    assert img_node["url"] == "https://cdn.pulsemetrics.io/assets/saas-pricing-hero.webp"
    for ntype in ("WebPage", "Article"):
        node = next(n for n in saas_graph if n.get("@type") == ntype)
        assert node["primaryImageOfPage"] == {"@id": img_node["@id"]}
        assert node["image"] == {"@id": img_node["@id"]}

    # 3. PostgreSQL Query Tuning Guide with fenced code block containing `#` comment + include_faq_schema=True
    pg_state = _base_rich_state(
        webpage_kind="Informational Technical Guide / Blog",
        brand_name="DataForge",
        site_base_url="https://dataforge.dev",
        slug="postgresql-query-tuning",
        title="PostgreSQL Query Tuning Guide | DataForge",
        description=(
            "Practical PostgreSQL query tuning guide covering EXPLAIN ANALYZE diagnostics, composite indexes, "
            "JSONB GIN tuning, and vacuum health."
        ),
        parts={
            "L4-901": "## Part 01: Overview\n\nEliminating slow sequential scans starts with accurate query plan telemetry.\n",
            "L4-902": (
                "## Part 02: Index Diagnostics\n\n"
                "### Inspecting Composite Filters\n\n"
                "Run `EXPLAIN (ANALYZE, BUFFERS)` before adding composite indexes so selectivity drives column order:\n\n"
                "```\n"
                "# Filter active enterprise tenants before sorting by created_at\n"
                "SELECT id, created_at FROM events WHERE tenant_id = 42 AND status = 'active' ORDER BY created_at DESC LIMIT 50;\n"
                "```\n\n"
                "Keep index predicates aligned with the leading equality columns so the planner avoids heap fetches.\n"
            ),
            "L4-903": "## Part 03: Memory & Parallelism\n\nTune `work_mem` cautiously based on active connection concurrency.\n",
            "L4-904": "## Part 04: Autovacuum Cadence\n\nAdjust per-table `autovacuum_vacuum_scale_factor` on high-churn queues.\n",
            "L4-905": "## Part 05: Indexing Pitfalls\n\nAvoid redundant overlapping indexes that slow down write throughput.\n",
            "L4-906": "## Part 06: Next Steps\n\nCapture your top ten slow digests in `pg_stat_statements` first.\n",
        },
    )
    pg_shared = render_deliverable(pg_state["fields"], site_base_url="https://dataforge.dev", analysis_date="2027-01-02", include_faq_schema=True)
    pg_shared_audit = audit_html_deliverable(pg_shared["html"], pg_shared["markdown"])
    assert pg_shared_audit["passed"] is True, pg_shared_audit["issues"]
    assert pg_shared_audit["h1_count"] == 1
    assert "<pre><code># Filter active enterprise tenants" in pg_shared["html"]
    assert pg_shared_audit["ssr_token_parity"] >= 0.99
    assert validate_json_ld_graph(pg_shared["json_ld"], allow_faq_schema=True)["has_faq_page"] is True

    # 4. API / Architecture Technical Deep Dive verifying API, SQL, CRM, and 'us' pronoun casing
    tech_state = _base_rich_state(
        webpage_kind="API / Architecture Technical Deep Dive",
        brand_name="SyncMesh",
        site_base_url="https://syncmesh.io",
        slug="api-sql-crm-architecture",
        title="api & sql crm Sync Architecture | SyncMesh",
        description=(
            "Explore how our api pipeline replicates sql tables and crm objects. "
            "Contact us for latency benchmarks across uk and eu regions."
        ),
        cta_label="Contact us",
        parts={
            "L4-901": "## Part 01: Overview\n\nOur api engine bridges sql warehouses and crm pipelines. Engineering teams rely on us for deterministic sync.\n",
            "L4-902": "## Part 02: Schema Contracts\n\nStrict idempotency keys guard every api write into downstream sql and crm targets.\n",
            "L4-903": "## Part 03: Delivery Pipeline\n\nBackpressure queues isolate bursty crm webhooks from core sql replicas.\n",
            "L4-904": "## Part 04: Throughput Benchmarks\n\nMeasured p99 api ingestion stays sub-80ms for uk and eu clusters.\n",
            "L4-905": "## Part 05: Failure Recovery\n\nDead-letter replay lets us reprocess malformed crm payloads safely.\n",
            "L4-906": "## Part 06: Next Steps\n\nContact us to benchmark your api, sql, and crm topology.\n",
        },
    )
    tech_audited = _run_standalone_audit(tech_state)
    assert tech_audited["fields"]["L6-501"]["status"] == "PASS"
    tech_node_rendered = _run_standalone_render(tech_audited)
    tech_shared_rendered = render_deliverable(
        tech_state["fields"],
        site_base_url="https://syncmesh.io",
        analysis_date="2027-01-02",
        include_faq_schema=True,
        brand_name="SyncMesh",
    )
    for label, rendered_doc, audit_doc in (
        ("shared", tech_shared_rendered, audit_html_deliverable(tech_shared_rendered["html"], tech_shared_rendered["markdown"])),
        ("standalone", tech_node_rendered["rendered"], tech_node_rendered["html_audit"]),
    ):
        assert audit_doc["passed"] is True, f"{label}: {audit_doc['issues']}"
        assert audit_doc["ssr_token_parity"] >= 0.99
        html_txt = rendered_doc["html"]
        md_txt = rendered_doc["markdown"]
        visible_html = re.sub(r"<(script|style|head)\b.*?</\1>", "", html_txt, flags=re.DOTALL | re.I)
        visible_html = re.sub(r"<[^>]+>", " ", visible_html)
        visible_md = re.sub(r"\(#[^)]+\)|https?://\S+", "", md_txt)
        for doc in (visible_html, visible_md):
            assert "API" in doc and "SQL" in doc and "CRM" in doc and "UK" in doc and "EU" in doc
            assert "Contact us" in doc
            assert "rely on us" in doc
            assert "lets us" in doc
            assert not re.search(r"\b(?:Contact|on|lets|for)\s+US\b", doc)
            assert not re.search(r"\b(?:api|sql|crm)\b", doc)
