"""Unit tests for standalone remote-chaining Langflow nodes and 10-flow remote chain runner."""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.build_langflow_flows import _build_template
from langflow_seo_app.run_flows import _DataShim, _shims
from langflow_seo_app.run_remote_langflow_chain import resolve_flow_endpoints, run_remote_chain
from langflow_seo_app.shared.column_registry import FLOW_SPECS
from langflow_seo_app.shared.html_seo_auditor import audit_html_deliverable

NODES_DIR = REPO_ROOT / "langflow_seo_app" / "nodes"


def _exec_node(filename: str, class_name: str, **attrs: Any) -> Any:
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
    inst = ns[class_name]()
    for k, v in attrs.items():
        setattr(inst, k, v)
    return inst


def _sample_state() -> dict[str, Any]:
    return {
        "dry_run": True,
        "brief": {
            "main_keyword": "uk construction adjudication and contract advisory",
            "brand_name": "Costs & Contracts",
            "site_base_url": "https://costsandcontracts.co.uk",
            "overall_site_description": "Specialist UK construction adjudication and JCT 2016/2024 contract advisory.",
            "engagement_flow_rule": "Initial confidential enquiry and written fee proposal are provided free of charge before any paid work begins.",
            "analysis_date": "2027-01-01",
            "include_faq_schema": True,
            "form_action_url": "https://costsandcontracts.co.uk/api/enquiry",
            "asset_manifest": {
                "L5-902-hero": {
                    "url": "https://cdn.costsandcontracts.co.uk/hero.webp",
                    "alt_text": "UK JCT advisory overview",
                    "width": 1200,
                    "height": 630,
                },
                "L5-903-1": {
                    "url": "https://cdn.costsandcontracts.co.uk/scope.webp",
                    "alt_text": "JCT review workflow",
                    "width": 800,
                    "height": 450,
                },
            },
        },
        "fields": {
            "L1-007": "https://costsandcontracts.co.uk",
            "L4-301": "UK Construction Adjudication | Costs & Contracts",
            "L4-302": "Fixed-scope UK construction adjudication support under JCT 2016/2024 and HGCRA 1996.",
            "L4-303": "uk-construction-adjudication",
            "L3-904": {
                "headline": "UK Construction Adjudication & JCT Advisory",
                "subheadline": "Our uk construction adjudication team works under jct 2016/2024.",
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
            "L4-901": "## Overview\n\nOur **uk construction adjudication** service supports contractors. Contact us today.\n",
            "L4-902": (
                "## Core Scope\n\n"
                "### JCT 2016/2024 Contract Reviews\n\n"
                "Detailed JCT 2016 and JCT 2024 payment schedule review and HGCRA 1996 notice audit.\n\n"
                "## Payment Notice Timing\n\n"
                "Statutory pay less notice timing rules and final account substantiation packs.\n"
            ),
            "L4-903": (
                "## Consultative Process\n\n"
                "### What Happens at the Free Initial Enquiry\n\n"
                "Send your contract form and notice correspondence for a free pre-quote assessment.\n"
            ),
            "L4-904": (
                "## Pricing Criteria\n\n"
                "### Quote-Driven Tiers and Stage Support\n\n"
                "Fees are quoted across Rapid Document Review, Adjudication Stage Support, and Commercial Retainer.\n"
            ),
            "L4-905": "## Out-of-Scope Boundaries\n\n### When Not to Use This Service\n\nNo outcome guarantee applies.\n",
            "L4-906": "## Next Steps\n\nSubmit your enquiry to receive a written fee proposal.\n",
            "L4-907": {
                "summary": "Deep article-grounded FAQs.",
                "items": [
                    {
                        "question": "What does a JCT 2016/2024 contract review cover?",
                        "answer": (
                            "A JCT 2016 and JCT 2024 contract review audits payment schedules, notice rules, and HGCRA 1996 "
                            "compliance in detail so teams know their exact entitlement before escalating a dispute. "
                            "Grounded in Part 03."
                        ),
                        "grounded_in": "L4-903",
                    },
                    {
                        "question": "How are the three pricing tiers and Stage Support quoted?",
                        "answer": (
                            "The Rapid Document Review, Adjudication Stage Support, and Commercial Retainer tiers are "
                            "quoted transparently in writing before any paid work begins.\n\n"
                            "*Grounded in [Part 05 — Pitfalls](#part-05).*"
                        ),
                        "grounded_in": "L4-905",
                    },
                ],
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
                            "author": None,
                        },
                    ],
                }
            },
            "L5-902": {"items": [{"asset_id": "hero-1"}]},
            "L5-903": {"items": [{"asset_id": "ill-1"}]},
        },
    }


def test_nodes_have_valid_ast_and_upstream_state_json_input() -> None:
    targets = (
        ("column_llm_node.py", "ColumnLLMNode"),
        ("faq_deep_node.py", "ArticleSectionExtractorNode"),
        ("schema_graph_node.py", "SchemaGraphNode"),
        ("cross_section_audit_node.py", "CrossSectionAuditNode"),
    )
    for fname, cls_name in targets:
        code = (NODES_DIR / fname).read_text(encoding="utf-8")
        tpl, field_order, _ = _build_template(code, {"__class_name__": cls_name})
        assert "upstream_state_json" in tpl
        assert "upstream_state_json" in field_order
        assert tpl["upstream_state_json"]["_input_type"] == "MultilineInput"
        assert tpl["upstream_state_json"]["required"] is False


def test_upstream_state_json_handoff_and_backwards_compat() -> None:
    base_state = _sample_state()
    state_json = json.dumps(base_state)

    with _shims():
        # 1. ColumnLLMNode: parses upstream_state_json when upstream_data is missing/empty
        col_node = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=None,
            upstream_state_json=state_json,
            field_id="L2-101",
            field_name="search_intent",
            output_type="json",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="",
            dynamic_prompt="",
            is_deterministic=False,
        )
        res_col = col_node.run_column().data
        assert "L2-101" in res_col["fields"]
        assert res_col["brief"]["brand_name"] == "Costs & Contracts"

        # Empty Data({}) also falls back to upstream_state_json
        col_node_empty = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim({}),
            upstream_state_json=state_json,
            field_id="L1-902",
            field_name="google_update_window",
            output_type="json",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="",
            dynamic_prompt="",
            is_deterministic=True,
        )
        assert col_node_empty.run_column().data["fields"]["L1-902"]["status"] == "OK"

        # Backwards compatibility: non-empty upstream_data takes precedence over upstream_state_json
        override_state = {"dry_run": True, "brief": {"main_keyword": "upstream wins"}, "fields": {}}
        col_node_compat = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(override_state),
            upstream_state_json=state_json,
            field_id="L4-303",
            field_name="slug",
            output_type="text",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="",
            dynamic_prompt="",
            is_deterministic=False,
        )
        assert col_node_compat.run_column().data["fields"]["L4-303"] == "upstream-wins"

        # 2. ArticleSectionExtractorNode
        ext_node = _exec_node(
            "faq_deep_node.py",
            "ArticleSectionExtractorNode",
            upstream_data=None,
            upstream_state_json=state_json,
        )
        res_ext = ext_node.extract_sections().data
        assert len(res_ext["faq_sections"]) == 6
        assert res_ext["faq_sections"][1]["field_id"] == "L4-902"

        # 3. SchemaGraphNode
        sch_node = _exec_node(
            "schema_graph_node.py",
            "SchemaGraphNode",
            upstream_data=_DataShim({}),
            upstream_state_json=state_json,
            include_faq_schema=True,
        )
        res_sch = sch_node.build_schema().data
        types = [n.get("@type") for n in res_sch["fields"]["L4-910"]["json_ld"]["@graph"]]
        assert "FAQPage" in types

        # 4. CrossSectionAuditNode
        aud_node = _exec_node(
            "cross_section_audit_node.py",
            "CrossSectionAuditNode",
            upstream_data=None,
            upstream_state_json=state_json,
        )
        res_aud = aud_node.run_audit().data
        assert res_aud["fields"]["L6-501"]["status"] in ("PASS", "FAIL")
        assert len(res_aud["fields"]["L6-501"]["items"]) == 7


def test_faq_anchor_grounder_standalone_fixes_off_by_one_and_strips_trailing_note() -> None:
    state = _sample_state()
    with _shims():
        grounder = _exec_node(
            "faq_deep_node.py",
            "FAQAnchorGrounderNode",
            upstream_data=_DataShim(state),
        )
        out = grounder.ground_faqs().data

    items = out["fields"]["L4-907"]["items"]
    assert out["faq_items_count"] == 2

    # Off-by-one L4-903 -> L4-902 + exact #anchor
    assert items[0]["original_grounded_in"] == "L4-903"
    assert items[0]["grounded_in"] == "L4-902"
    assert items[0]["grounded_label"] == "Part 02"
    assert items[0]["regounded"] is True
    assert items[0]["grounded_href"] == "#jct-20162024-contract-reviews"
    assert "Grounded in Part 03" not in items[0]["answer"]

    # Off-by-one L4-905 -> L4-904 + stripped trailing markdown citation
    assert items[1]["original_grounded_in"] == "L4-905"
    assert items[1]["grounded_in"] == "L4-904"
    assert items[1]["grounded_label"] == "Part 04"
    assert items[1]["regounded"] is True
    assert items[1]["grounded_href"] == "#quote-driven-tiers-and-stage-support"
    assert "Grounded in" not in items[1]["answer"]


def test_html5_render_node_standalone_ssr_and_audit() -> None:
    state = _sample_state()
    # Add 8 more FAQs so full 10-FAQ structure is present too
    for idx in range(3, 11):
        state["fields"]["L4-907"]["items"].append({
            "question": f"How does step {idx} of payment notice timing apply under JCT 2016/2024?",
            "answer": "Payment notice timing and statutory pay less notices govern interim valuation cycles under JCT 2016/2024 and HGCRA 1996 so parties preserve cashflow entitlement.",
            "grounded_in": "L4-902",
        })

    with _shims():
        renderer = _exec_node(
            "html5_render_node.py",
            "HTML5RenderNode",
            upstream_data=_DataShim(state),
        )
        out = renderer.render_page().data

    assert out["render_requested"] is True
    rendered = out["rendered"]
    html = rendered["html"]
    md = rendered["markdown"]
    aud = out["html_audit"]

    assert aud["passed"] is True, aud["issues"]
    assert aud["invalid_nested_lists"] == 0
    assert aud["empty_visual_slots"] == 0
    assert aud["leaked_slot_labels"] == []
    assert aud["self_linking_ctas"] == 0
    assert aud["json_ld_null_values"] == 0
    assert aud["lowercase_uk_hits"] == 0
    assert aud["ssr_token_parity"] >= 0.98

    # Form action & asset manifest
    assert 'action="https://costsandcontracts.co.uk/api/enquiry"' in html
    assert 'data-endpoint-status="connect-cms-form-endpoint"' not in html
    assert '<img src="https://cdn.costsandcontracts.co.uk/hero.webp" alt="UK JCT advisory overview" width="1200" height="630" loading="lazy">' in html
    assert '<img src="https://cdn.costsandcontracts.co.uk/scope.webp" alt="JCT review workflow" width="800" height="450" loading="lazy">' in html

    # Zero Slot leaks, zero empty aria-hidden divs, valid nested ToC, clickable FAQ links
    assert "Slot:" not in html
    assert "primary_outcome" not in html
    assert 'aria-hidden="true"' not in html
    assert "visual-slot" not in html
    toc_html = html.split("</nav>")[0]
    assert "Part 02: Core Scope" in toc_html
    assert "JCT 2016/2024 Contract Reviews" in toc_html
    assert "Payment Notice Timing" in toc_html
    assert "<ul>\n<li><a href=" in toc_html
    assert 'Grounded in <a href="#jct-20162024-contract-reviews">' in html

    # Cross-check with shared html_seo_auditor
    shared_aud = audit_html_deliverable(html, md)
    assert shared_aud["passed"] is True, shared_aud["issues"]


def test_remote_chain_endpoints_and_mocked_10flow_chain(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for sp in FLOW_SPECS:
        ep = resolve_flow_endpoints(str(sp["flow_id"]))
        assert ep["entry_node"]
        assert ep["output_component"]

    # Mock remote langflow-v2 HTTP calls and execute flows locally via run_flows.execute_flow
    from langflow_seo_app import run_flows, run_remote_langflow_chain as rchain

    flow_id_to_key = {f"uuid-{sp['flow_id']}": str(sp["flow_id"]) for sp in FLOW_SPECS}
    deleted_keys: list[str] = []

    monkeypatch.setattr(rchain, "_headers", lambda _base: {"Content-Type": "application/json", "Authorization": "Bearer fake-jwt"})

    def _fake_req(url: str, method: str, hdrs: dict[str, str], payload: dict[str, Any] | None = None, timeout_s: int = 120) -> Any:
        if method == "POST" and url.endswith("/api/v1/api_key/"):
            return {"id": "key-123", "api_key": "lf-ephemeral-test"}
        if method == "DELETE" and url.endswith("/api/v1/api_key/key-123"):
            deleted_keys.append("key-123")
            return {}
        if method == "GET" and "/api/v1/flows/" in url:
            flows = []
            for sp in FLOW_SPECS:
                ep = resolve_flow_endpoints(str(sp["flow_id"]))
                flows.append({"id": f"uuid-{sp['flow_id']}", "name": ep["flow_title"]})
            return {"flows": flows}
        if method == "POST" and "/api/v1/run/" in url:
            assert hdrs.get("x-api-key") == "lf-ephemeral-test"
            fid = url.split("/api/v1/run/")[1].split("?")[0]
            fkey = flow_id_to_key[fid]
            ep = resolve_flow_endpoints(fkey)
            assert payload is not None
            assert payload["output_component"] == ep["output_component"]
            tweaks = payload["tweaks"][ep["entry_node"]]
            if fkey == "01_preparation_intake_and_dna":
                assert tweaks["dry_run"] is True
                st = run_flows.execute_flow(rchain.FLOWS_DIR / f"{fkey}.json", {"intake_overrides": tweaks, "dry_run": True}, live=False)
            else:
                import base64
                raw_usj = tweaks["upstream_state_json"]
                assert raw_usj.startswith("b64:")
                upstream = json.loads(base64.b64decode(raw_usj[4:]).decode("utf-8"))
                st = run_flows.execute_flow(rchain.FLOWS_DIR / f"{fkey}.json", upstream, live=False)
            return {"outputs": [{"outputs": [{"results": {"result": {"data": st}}}]}]}
        raise AssertionError(f"Unexpected HTTP call: {method} {url}")

    monkeypatch.setattr(rchain, "_req", _fake_req)
    out_file = tmp_path / "remote_langflow_10flow_chain.json"
    rep = run_remote_chain(base_url="https://langflow-v2.example.run.app", live=False, output_path=out_file)

    assert deleted_keys == ["key-123"]
    assert rep["all_passed"] is True
    assert len(rep["flows"]) == 10
    assert rep["columns_filled"] == 60
    assert rep["empty_columns"] == []
    assert rep["html_audit"]["passed"] is True
    assert out_file.is_file()
