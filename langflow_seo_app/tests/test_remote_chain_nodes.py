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
from langflow_seo_app.shared.column_registry import ACTIVE_FIELD_ORDER, FLOW_SPECS
from langflow_seo_app.shared.excel_exporter import read_xlsx_rows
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
        assert len(res_aud["fields"]["L6-501"]["items"]) in (7, 10)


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
    pack_dir = tmp_path / "custom_pack"
    rep = run_remote_chain(
        base_url="https://langflow-v2.example.run.app",
        live=False,
        output_path=out_file,
        export_dir=pack_dir,
    )

    assert deleted_keys == ["key-123"]
    assert rep["all_passed"] is True
    assert len(rep["flows"]) == 10
    assert rep["columns_filled"] == 60
    assert rep["empty_columns"] == []
    assert rep["html_audit"]["passed"] is True
    assert out_file.is_file()

    state_file = tmp_path / "remote_chain_state.json"
    assert state_file.is_file()
    saved_state = json.loads(state_file.read_text(encoding="utf-8"))
    assert len(saved_state["fields"]) >= 60

    expected_pack_files = (
        "article.html",
        "article.md",
        "faq_10_deep.json",
        "schema_graph.json",
        "html_audit_report.json",
        "webpage_63col.csv",
        "webpage_63col.xlsx",
    )
    for fname in expected_pack_files:
        assert (pack_dir / fname).is_file(), f"Missing exported file {fname}"

    xlsx_rows = read_xlsx_rows((pack_dir / "webpage_63col.xlsx").read_bytes())
    assert len(xlsx_rows) == 2
    assert len(xlsx_rows[0]) == 63
    assert len(xlsx_rows[1]) == 63
    active_filled = sum(1 for val in xlsx_rows[1][: len(ACTIVE_FIELD_ORDER)] if str(val).strip())
    assert active_filled == 60

    # Verify default remote_pack + --resume-from / --state-in skips Flows 01..05
    resumed_calls: list[str] = []

    def _fake_req_resume(url: str, method: str, hdrs: dict[str, str], payload: dict[str, Any] | None = None, timeout_s: int = 120) -> Any:
        if method == "POST" and "/api/v1/run/" in url:
            fid = url.split("/api/v1/run/")[1].split("?")[0]
            resumed_calls.append(flow_id_to_key[fid])
        return _fake_req(url, method, hdrs, payload, timeout_s=timeout_s)

    monkeypatch.setattr(rchain, "_req", _fake_req_resume)
    resumed_out = tmp_path / "resumed" / "report.json"
    rep_resumed = run_remote_chain(
        base_url="https://langflow-v2.example.run.app",
        live=False,
        output_path=resumed_out,
        resume_from=6,
        state_in=state_file,
    )
    assert rep_resumed["all_passed"] is True
    assert len(rep_resumed["flows"]) == 5
    assert resumed_calls[0] == "06_schema_and_commerce"
    assert resumed_calls[-1] == "10_expansion_and_repurposing"
    assert (resumed_out.parent / "remote_pack" / "webpage_63col.xlsx").is_file()


class _FakeHTTPResp:
    def __init__(self, payload: dict[str, Any], status: int = 200) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResp":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_column_llm_node_no_700_cap_template_resolution_and_langfuse(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.request

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-token")
    monkeypatch.setenv("LANGFUSE_HOST", "https://langfuse.example.test")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test-val")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test-val")

    long_upstream = "## Overview\n\n" + ("Detailed JCT 2016 adjudication guidance. " * 45) + "TAIL_MARKER_BEYOND_1500"
    assert len(long_upstream) > 1500

    state = _sample_state()
    state["dry_run"] = False
    state["fields"]["L4-901"] = long_upstream
    state["fields"]["L4-903"] = "Three-step pre-quote contract assessment workflow."
    state["fields"]["L1-905"] = {"dynamic_site_dna_and_prompt_adapter": "UK construction adjudication tone"}

    captured_llm_bodies: list[dict[str, Any]] = []
    captured_langfuse: list[tuple[str, str, dict[str, Any]]] = []

    def _fake_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        url = req.full_url
        body = json.loads(req.data.decode("utf-8"))
        if "api.deepseek.com" in url:
            captured_llm_bodies.append(body)
            return _FakeHTTPResp(
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    "## Core Scope\n\n"
                                    "### Contract Audit Scope\n\n"
                                    "Comprehensive JCT 2016/2024 payment schedule review without hidden placeholders.\n"
                                )
                            }
                        }
                    ]
                }
            )
        if "/api/public/ingestion" in url:
            auth_hdr = req.get_header("Authorization") or ""
            captured_langfuse.append((url, auth_hdr, body))
            return _FakeHTTPResp({"successes": ["ok"]})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    with _shims():
        node = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state),
            field_id="L4-902",
            field_name="longform_part_02_core_deep_dive",
            output_type="markdown",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Adopt {{row.L1-905.dynamic_site_dna_and_prompt_adapter}}.",
            dynamic_prompt="Build Part 02 aligned with {{row.L4-903}} for {{keyword}}.",
            is_deterministic=False,
        )
        out = node.run_column().data

    assert len(captured_llm_bodies) == 1
    sent_sys = captured_llm_bodies[0]["messages"][0]["content"]
    sent_user = captured_llm_bodies[0]["messages"][1]["content"]
    assert "TAIL_MARKER_BEYOND_1500" in sent_user
    assert "{{row." not in sent_sys and "{{row." not in sent_user and "{{keyword}}" not in sent_user
    assert "Three-step pre-quote contract assessment workflow." in sent_user
    assert "UK construction adjudication tone" in sent_sys
    assert out["fields"]["L4-902"].startswith("## Core Scope")

    assert len(captured_langfuse) == 1
    lf_url, lf_auth, lf_body = captured_langfuse[0]
    assert lf_url == "https://langfuse.example.test/api/public/ingestion"
    assert lf_auth.startswith("Basic ")
    assert lf_body["batch"][0]["type"] == "generation-create"
    assert lf_body["batch"][0]["body"]["name"] == "langflow.L4-902"

    # Best-effort telemetry: Langfuse failure must NOT block execution
    def _failing_lf_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        if "/api/public/ingestion" in req.full_url:
            raise OSError("langfuse unreachable")
        return _fake_urlopen(req, timeout=timeout)

    monkeypatch.setattr(urllib.request, "urlopen", _failing_lf_urlopen)
    with _shims():
        node2 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state),
            field_id="L4-902",
            field_name="longform_part_02_core_deep_dive",
            output_type="markdown",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Be accurate.",
            dynamic_prompt="Write Part 02.",
            is_deterministic=False,
        )
        out2 = node2.run_column().data
    assert out2["fields"]["L4-902"].startswith("## Core Scope")


def test_column_llm_node_l4_hygiene_retries_and_meta_length_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.request

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-token")
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)
    monkeypatch.delenv("SEO_LANGFUSE_HOST", raising=False)

    state = _sample_state()
    state["dry_run"] = False
    state["brief"]["source_text"] = "JCT 2016/2024 and HGCRA 1996 advisory only. Quote-driven fixed-scope tiers."

    prompts_seen: list[str] = []
    l4_904_responses = [
        # Attempt 1: multiple L4 hygiene defects (orphan opening, {{row.*}}, L4-903 leak, HGCRA misstatement, dup heading, invented rate, SEO FAQs, checklist)
        (
            "Orphan intro before heading.\n\n"
            "## Pricing Criteria\n\n"
            "### Pricing Criteria: Detailed Breakdown\n\n"
            "See {{row.L4-903}} and L4-903 plus our SEO FAQs. Fees start at £450 per hour.\n"
            "Under HGCRA 1996, the statutory 7-day Response applies and extending the 28-day decision by 14 days requires both parties' consent.\n\n"
            "## Self-verification checklist\n\n- Checked.\n"
        ),
        # Attempt 2: clean L4-904 output
        (
            "## Pricing Criteria and Fixed-Scope Tiers\n\n"
            "### Quote-Driven Engagement Structure\n\n"
            "Written fee proposals are issued after a free confidential initial enquiry without hourly surprises.\n\n"
            "### Statutory Timeline Accuracy\n\n"
            "Under HGCRA 1996 s.108(2)(d), the referring party alone may consent to extending the 28-day decision by up to 14 days, "
            "while both parties' consent is required only beyond 14 days.\n"
        ),
    ]

    def _fake_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        prompts_seen.append(body["messages"][1]["content"])
        return _FakeHTTPResp({"choices": [{"message": {"content": l4_904_responses.pop(0)}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    with _shims():
        node = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state),
            field_id="L4-904",
            field_name="longform_part_04_proof_cases_data",
            output_type="markdown",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Be precise.",
            dynamic_prompt="Draft pricing criteria.",
            is_deterministic=False,
        )
        out = node.run_column().data

    assert len(prompts_seen) == 2
    assert "HYGIENE FIX REQUIRED" in prompts_seen[1]
    assert "VAL_L4_ORPHAN_OPENING" in prompts_seen[1]
    assert "VAL_L4_PROCESS_LEAKAGE" in prompts_seen[1]
    assert "VAL_L4_INTRA_PART_HEADING_DUPLICATION" in prompts_seen[1]
    assert "VAL_L4_INVENTED_CURRENCY_OR_RATE" in prompts_seen[1]
    assert "VAL_TEMPLATE_LEAK" in prompts_seen[1]
    assert "VAL_FACTUAL_META_LEAKAGE" in prompts_seen[1]
    assert "VAL_HGCRA_STATUTORY_MISSTATEMENT" in prompts_seen[1]
    assert out["fields"]["L4-904"].startswith("## Pricing Criteria and Fixed-Scope Tiers")

    # Verify L4-301 (45-60 chars) & L4-302 (120-160 chars) quote/prefix/newline cleanup
    meta_responses = [
        'SEO Title: "UK Construction Adjudication | Costs & Contracts"\nExtra notes ignored',
        'Meta description: "Specialist UK construction adjudication and JCT 2016/2024 contract advisory with free initial enquiry and clear fixed-scope written fee proposals."\nIgnore line 2',
    ]

    def _fake_meta_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        return _FakeHTTPResp({"choices": [{"message": {"content": meta_responses.pop(0)}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_meta_urlopen)
    with _shims():
        n301 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state),
            field_id="L4-301",
            field_name="seo_meta_title",
            output_type="text",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="One line.",
            dynamic_prompt="Write SEO title.",
            is_deterministic=False,
        )
        t_out = n301.run_column().data["fields"]["L4-301"]
        n302 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state),
            field_id="L4-302",
            field_name="seo_meta_description",
            output_type="text",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="One line.",
            dynamic_prompt="Write meta description.",
            is_deterministic=False,
        )
        d_out = n302.run_column().data["fields"]["L4-302"]

    assert "\n" not in t_out and not t_out.startswith("SEO Title:") and '"' not in t_out
    assert 45 <= len(t_out) <= 60
    assert "\n" not in d_out and not d_out.lower().startswith("meta description:") and '"' not in d_out
    assert 120 <= len(d_out) <= 160
