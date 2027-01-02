"""Cycle 9 regression tests: ColumnLLMNode 8-gram boilerplate self-heal & domain-agnostic L6-501.items[9]."""
from __future__ import annotations

import ast
import copy
import io
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.run_flows import _DataShim, _shims
from langflow_seo_app.run_remote_langflow_chain import DEFAULT_BRIEF_TWEAKS
from langflow_seo_app.shared.text_hygiene import check_factual_and_meta_leakage, check_l4_part_hygiene
from langflow_seo_app.tests.test_cycle2_parity import _clean_jct_state, _clean_saas_state

NODES_DIR = REPO_ROOT / "langflow_seo_app" / "nodes"


class _FakeHTTPResp(io.BytesIO):
    def __init__(self, payload: dict[str, Any]) -> None:
        super().__init__(json.dumps(payload).encode("utf-8"))

    def __enter__(self) -> "_FakeHTTPResp":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _load_node_module(filename: str) -> dict[str, Any]:
    code = (NODES_DIR / filename).read_text(encoding="utf-8")
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if (node.module or "").startswith("langflow_seo_app") or node.level > 0:
                raise AssertionError(f"{filename} must be standalone (found import from {node.module!r}, level={node.level})")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("langflow_seo_app"):
                    raise AssertionError(f"{filename} must be standalone (found import {alias.name!r})")
    ns: dict[str, Any] = {}
    exec(compile(code, str(NODES_DIR / filename), "exec"), ns)
    return ns


def _exec_node(filename: str, class_name: str, **attrs: Any) -> Any:
    ns = _load_node_module(filename)
    inst = ns[class_name]()
    for k, v in attrs.items():
        setattr(inst, k, v)
    return inst


def test_edited_nodes_ast_purity_and_b64_strict_false() -> None:
    for fname in ("column_llm_node.py", "cross_section_audit_node.py"):
        src = (NODES_DIR / fname).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("langflow_seo_app"), f"{fname} imported {node.module}"
                assert node.level == 0, f"{fname} has relative import level={node.level}"
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("langflow_seo_app"), f"{fname} imported {alias.name}"
        assert "b64:" in src, f"{fname} missing b64: decoding"
        assert "strict=False" in src, f"{fname} missing strict=False decoding"


def test_column_llm_node_self_heals_boilerplate_on_l4_901_l3_905_and_l4_908(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-token")
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)
    monkeypatch.delenv("SEO_LANGFUSE_HOST", raising=False)

    # 1) L4-901 markdown: exact Cycle 8 repeated 8-gram 4x on draft 1, clean on draft 2
    phrase_l4 = "jct 2016 2024 contract audits and payment notice"
    l4_bad = (
        "## Part 01: Overview\n\n"
        f"We deliver {phrase_l4} reviews for contractors. "
        f"Our scope covers {phrase_l4} reviews before formal disputes. "
        f"Every brief begins with {phrase_l4} checks on site terms. "
        f"Teams rely on {phrase_l4} precision across projects.\n"
    )
    l4_clean = (
        "## Part 01: Overview\n\n"
        "We deliver JCT 2016/2024 contract audits and payment notice reviews for contractors. "
        "Each instruction begins with a clear assessment of interim applications, pay less timing, and statutory compliance.\n"
    )

    prompts_l4: list[str] = []
    l4_queue = [l4_bad, l4_clean]

    def _fake_urlopen_l4(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        prompts_l4.append(body["messages"][1]["content"])
        return _FakeHTTPResp({"choices": [{"message": {"content": l4_queue.pop(0)}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen_l4)
    state_l4 = {"brief": dict(DEFAULT_BRIEF_TWEAKS), "fields": {}, "dry_run": False}
    with _shims():
        node_l4 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state_l4),
            field_id="L4-901",
            field_name="longform_part_01_intro_bluf",
            output_type="markdown",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Write UK practitioner prose.",
            dynamic_prompt="Draft Part 01 for {{keyword}}.",
            is_deterministic=False,
        )
        out_l4 = node_l4.run_column().data

    assert len(prompts_l4) == 2
    assert "HYGIENE FIX REQUIRED" in prompts_l4[1]
    assert "VAL_BOILERPLATE_REPETITION" in prompts_l4[1]
    assert phrase_l4 in prompts_l4[1]
    assert out_l4["fields"]["L4-901"] == l4_clean.strip()

    # 2) L3-905 JSON: exact Cycle 8 repeated 8-gram 4x across JSON fields, clean JSON on draft 2
    phrase_offer = "free confidential initial enquiry and written fee proposal"
    offer_bad = {
        "summary": f"Start with a {phrase_offer} before any paid instruction.",
        "core_offer": f"Clients receive a {phrase_offer} tailored to their contract.",
        "items": [
            {"slot": "primary_outcome", "copy": f"Every stage uses a {phrase_offer}."},
            {"slot": "scope_boundary", "copy": "Advisory scope only; no guaranteed outcome."},
        ],
        "risk_reversal_guarantee": f"Guaranteed {phrase_offer} prior to engagement.",
    }
    offer_clean = {
        "summary": "Fixed-scope advisory tiers backed by an initial confidential enquiry.",
        "core_offer": "Receive a tailored written fee proposal before committing to paid work.",
        "items": [
            {"slot": "primary_outcome", "copy": "Clear scope and milestone deliverables agreed upfront."},
            {"slot": "scope_boundary", "copy": "Advisory support only; no guaranteed tribunal result."},
        ],
        "risk_reversal_guarantee": "Zero charges until you approve our written fee schedule.",
    }

    prompts_offer: list[str] = []
    offer_queue = [json.dumps(offer_bad), json.dumps(offer_clean)]

    def _fake_urlopen_offer(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        prompts_offer.append(body["messages"][1]["content"])
        return _FakeHTTPResp({"choices": [{"message": {"content": offer_queue.pop(0)}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen_offer)
    state_offer = {"brief": dict(DEFAULT_BRIEF_TWEAKS), "fields": {}, "dry_run": False}
    with _shims():
        node_offer = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state_offer),
            field_id="L3-905",
            field_name="conversion_offer_stack",
            output_type="json",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Return valid JSON.",
            dynamic_prompt="Draft Conversion Offer Stack.",
            is_deterministic=False,
        )
        out_offer = node_offer.run_column().data

    assert len(prompts_offer) == 2
    assert "HYGIENE FIX REQUIRED" in prompts_offer[1]
    assert "VAL_BOILERPLATE_REPETITION" in prompts_offer[1]
    assert phrase_offer in prompts_offer[1]
    assert out_offer["fields"]["L3-905"] == offer_clean

    # 3) L4-908 JSON: catches 4x repeated 8-gram and accepts clean second draft
    phrase_micro = "submit your contract papers for fixed fee review"
    micro_bad = {
        "items": [
            {"objection": "Cost uncertainty", "microcopy": f"Simply {phrase_micro} before paying."},
            {"objection": "Delay worry", "microcopy": f"You can {phrase_micro} within minutes."},
            {"objection": "Confidentiality", "microcopy": f"Privately {phrase_micro} under NDA."},
            {"objection": "Scope clarity", "microcopy": f"Always {phrase_micro} prior to instruction."},
        ]
    }
    micro_clean = {
        "items": [
            {"objection": "Cost uncertainty", "microcopy": "Approve a written fixed-scope quote before any billing begins."},
            {"objection": "Delay worry", "microcopy": "Share your key notices for an initial timetable triage."},
            {"objection": "Confidentiality", "microcopy": "All submitted contract schedules remain strictly confidential."},
            {"objection": "Scope clarity", "microcopy": "Confirm exact deliverables across Tier 1 to Tier 3 upfront."},
        ]
    }
    prompts_micro: list[str] = []
    micro_queue = [json.dumps(micro_bad), json.dumps(micro_clean)]

    def _fake_urlopen_micro(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        prompts_micro.append(body["messages"][1]["content"])
        return _FakeHTTPResp({"choices": [{"message": {"content": micro_queue.pop(0)}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen_micro)
    with _shims():
        node_micro = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state_offer),
            field_id="L4-908",
            field_name="objection_snapping_microcopy",
            output_type="json",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Return valid JSON.",
            dynamic_prompt="Draft objection-snapping microcopy.",
            is_deterministic=False,
        )
        out_micro = node_micro.run_column().data

    assert len(prompts_micro) == 2
    assert "VAL_BOILERPLATE_REPETITION" in prompts_micro[1]
    assert phrase_micro in prompts_micro[1]
    assert out_micro["fields"]["L4-908"] == micro_clean


def test_shared_and_audit_boilerplate_strictness_preserved() -> None:
    phrase = "jct 2016 2024 contract audits and payment notice"
    body_4x = "## Part 01: Overview\n\n" + ". ".join([phrase] * 4) + "."
    body_3x = "## Part 01: Overview\n\n" + ". ".join([phrase] * 3) + "."
    assert any("VAL_BOILERPLATE_REPETITION" in e for e in check_factual_and_meta_leakage(body_4x))
    assert any("VAL_BOILERPLATE_REPETITION" in e for e in check_l4_part_hygiene("L4-901", body_4x, {}))
    assert check_factual_and_meta_leakage(body_3x) == []


def test_cross_section_audit_domain_agnostic_item9_and_strict_hgcra() -> None:
    with _shims():
        # 1. Non-legal B2B SaaS brief (MetricPulse) -> PASS with zero "HGCRA" string in L6-501.items[9].detail
        saas_state = copy.deepcopy(_clean_saas_state())
        saas_state["brief"]["brand_name"] = "MetricPulse"
        saas_state["brief"]["site_base_url"] = "https://metricpulse.io"
        saas_res = _exec_node(
            "cross_section_audit_node.py",
            "CrossSectionAuditNode",
            upstream_data=_DataShim(saas_state),
        ).run_audit().data
        saas_item9 = saas_res["fields"]["L6-501"]["items"][9]
        assert saas_item9["check"] == "factual_statutory_and_boilerplate_clean"
        assert saas_item9["status"] == "PASS"
        assert saas_item9["detail"] == "Zero domain/statutory misstatements or excessive 8-word boilerplate repetition."
        assert "HGCRA" not in saas_item9["detail"]

        # 2. JCT/HGCRA brief -> PASS with exact HGCRA wording in L6-501.items[9].detail
        jct_state = copy.deepcopy(_clean_jct_state())
        jct_res = _exec_node(
            "cross_section_audit_node.py",
            "CrossSectionAuditNode",
            upstream_data=_DataShim(jct_state),
        ).run_audit().data
        jct_item9 = jct_res["fields"]["L6-501"]["items"][9]
        assert jct_item9["check"] == "factual_statutory_and_boilerplate_clean"
        assert jct_item9["status"] == "PASS"
        assert jct_item9["detail"] == "Zero HGCRA statutory misstatements or excessive 8-word boilerplate repetition."

        # 3. Non-legal B2B SaaS brief that leaks a real HGCRA misstatement -> STILL FAILS strictly!
        saas_leak = copy.deepcopy(saas_state)
        saas_leak["fields"]["L4-903"] += (
            "\nUnder HGCRA 1996 adjudication rules, the statutory 7-day Response deadline applies.\n"
        )
        leak_res = _exec_node(
            "cross_section_audit_node.py",
            "CrossSectionAuditNode",
            upstream_data=_DataShim(saas_leak),
        ).run_audit().data
        leak_item9 = leak_res["fields"]["L6-501"]["items"][9]
        assert leak_res["fields"]["L6-501"]["status"] == "FAIL"
        assert leak_item9["status"] == "FAIL"
        assert "VAL_HGCRA_STATUTORY_MISSTATEMENT" in leak_item9["detail"]


def test_column_llm_node_self_heals_boilerplate_across_all_fields_l3_904_l5_906_l7_604(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-token")
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)
    monkeypatch.delenv("SEO_LANGFUSE_HOST", raising=False)

    # 1) Flow 03 L3-904: exact Cycle 10 live JCT finding (8-gram repeated 4x across a 9-key JSON dict)
    phrase_jct = "advisory only within jct 2016 2024 and hgcra"
    l3_904_bad = {
        "headline": "UK Construction Adjudication & JCT Dispute Support",
        "subheadline": f"Specialist {phrase_jct} guidance for contractors and employers.",
        "value_proposition": f"Scope remains {phrase_jct} prior to any formal referral.",
        "primary_cta": "Request Free Initial Enquiry",
        "secondary_cta": "Review Fixed-Scope Fee Tiers",
        "trust_bar": f"Transparent {phrase_jct} positioning before paid work begins.",
        "proof_points": ["Quote-driven fixed-scope proposals", "Clear statutory timetable triage"],
        "scope_boundary": f"Engagement strictly {phrase_jct} with no guaranteed tribunal result.",
        "confidence": 0.92,
    }
    assert len(l3_904_bad) == 9
    l3_904_clean = {
        "headline": "UK Construction Adjudication & JCT Dispute Support",
        "subheadline": "Specialist JCT 2016/2024 and HGCRA 1996 advisory guidance for contractors and employers.",
        "value_proposition": "Receive a fixed-scope written fee proposal after your confidential initial enquiry.",
        "primary_cta": "Request Free Initial Enquiry",
        "secondary_cta": "Review Fixed-Scope Fee Tiers",
        "trust_bar": "Transparent practitioner review before any paid instruction begins.",
        "proof_points": ["Quote-driven fixed-scope proposals", "Clear statutory timetable triage"],
        "scope_boundary": "Advisory support only; outcomes depend on the contract record and adjudicator.",
        "confidence": 0.94,
    }
    assert len(l3_904_clean) == 9

    prompts_l3: list[str] = []
    l3_queue = [json.dumps(l3_904_bad), json.dumps(l3_904_clean)]

    def _fake_urlopen_l3(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        prompts_l3.append(body["messages"][1]["content"])
        return _FakeHTTPResp({"choices": [{"message": {"content": l3_queue.pop(0)}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen_l3)
    state_l3 = {"brief": dict(DEFAULT_BRIEF_TWEAKS), "fields": {}, "dry_run": False}
    with _shims():
        node_l3 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state_l3),
            field_id="L3-904",
            field_name="hero_confidence_block",
            output_type="json",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Return valid 9-key hero JSON.",
            dynamic_prompt="Draft hero confidence block for {{keyword}}.",
            is_deterministic=False,
        )
        out_l3 = node_l3.run_column().data

    assert len(prompts_l3) == 2
    assert "NO BOILERPLATE REPETITION" in prompts_l3[0]
    assert "HYGIENE FIX REQUIRED" in prompts_l3[1]
    assert "ONE complete valid JSON object matching the required schema" in prompts_l3[1]
    assert "VAL_BOILERPLATE_REPETITION" in prompts_l3[1]
    assert phrase_jct in prompts_l3[1]
    assert "4 times" in prompts_l3[1]
    assert out_l3["fields"]["L3-904"] == l3_904_clean

    # 2) Flow 07 L5-906 (social_thumbnail_variants) & Flow 10 L7-604 (topic_cluster_spoke_expansion_plan)
    phrase_l5 = "request free initial enquiry before paid work begins"
    l5_bad = {
        "summary": f"Thumbnails highlight {phrase_l5} across channels.",
        "items": [
            {"variant_id": "v1", "on_image_headline": "Fixed-Scope JCT Review", "image_generation_prompt": f"Clean editorial card saying {phrase_l5}."},
            {"variant_id": "v2", "on_image_headline": "Payment Notice Triage", "image_generation_prompt": f"Minimalist banner showing {phrase_l5}."},
            {"variant_id": "v3", "on_image_headline": "Pay Less Timetable", "image_generation_prompt": f"High-contrast typographic layout with {phrase_l5}."},
        ],
        "confidence": 0.9,
    }
    l5_clean = {
        "summary": "Distinct non-clickbait thumbnail hooks across search and social placements.",
        "items": [
            {"variant_id": "v1", "on_image_headline": "Fixed-Scope JCT Review", "image_generation_prompt": "Clean editorial card with written fee proposal badge."},
            {"variant_id": "v2", "on_image_headline": "Payment Notice Triage", "image_generation_prompt": "Minimalist banner illustrating HGCRA notice milestones."},
            {"variant_id": "v3", "on_image_headline": "Pay Less Timetable", "image_generation_prompt": "High-contrast typographic layout highlighting response deadlines."},
        ],
        "confidence": 0.93,
    }
    prompts_l5: list[str] = []
    l5_queue = [json.dumps(l5_bad), json.dumps(l5_clean)]

    def _fake_urlopen_l5(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        prompts_l5.append(body["messages"][1]["content"])
        return _FakeHTTPResp({"choices": [{"message": {"content": l5_queue.pop(0)}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen_l5)
    with _shims():
        node_l5 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state_l3),
            field_id="L5-906",
            field_name="social_thumbnail_variants",
            output_type="json",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Return valid JSON.",
            dynamic_prompt="Draft social thumbnail variants.",
            is_deterministic=False,
        )
        out_l5 = node_l5.run_column().data

    assert len(prompts_l5) == 2
    assert "VAL_BOILERPLATE_REPETITION" in prompts_l5[1]
    assert phrase_l5 in prompts_l5[1]
    assert out_l5["fields"]["L5-906"] == l5_clean

    phrase_l7 = "reciprocal hub and spoke internal link anchor text"
    l7_bad = {
        "summary": f"Cluster plan using {phrase_l7} throughout.",
        "items": [
            {"slug": "/pay-less-notices", "note": f"Include {phrase_l7} in intro."},
            {"slug": "/referral-notice-timing", "note": f"Place {phrase_l7} near checklist."},
            {"slug": "/jct-interim-payments", "note": f"Maintain {phrase_l7} across spokes."},
        ],
        "confidence": 0.9,
    }
    l7_clean = {
        "summary": "Non-cannibalizing spoke plan with distinct sub-queries and reciprocal links.",
        "items": [
            {"slug": "/pay-less-notices", "note": "Link back to main adjudication guide from summary box."},
            {"slug": "/referral-notice-timing", "note": "Cross-reference statutory referral steps cleanly."},
            {"slug": "/jct-interim-payments", "note": "Bridge valuation timing queries to the hub overview."},
        ],
        "confidence": 0.95,
    }
    prompts_l7: list[str] = []
    l7_queue = [json.dumps(l7_bad), json.dumps(l7_clean)]

    def _fake_urlopen_l7(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        prompts_l7.append(body["messages"][1]["content"])
        return _FakeHTTPResp({"choices": [{"message": {"content": l7_queue.pop(0)}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen_l7)
    with _shims():
        node_l7 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state_l3),
            field_id="L7-604",
            field_name="topic_cluster_spoke_expansion_plan",
            output_type="json",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Return valid JSON.",
            dynamic_prompt="Draft spoke expansion plan.",
            is_deterministic=False,
        )
        out_l7 = node_l7.run_column().data

    assert len(prompts_l7) == 2
    assert "VAL_BOILERPLATE_REPETITION" in prompts_l7[1]
    assert phrase_l7 in prompts_l7[1]
    assert out_l7["fields"]["L7-604"] == l7_clean

    # 3) Exhausted 3-attempt retry budget emits best candidate cleanly without crashing
    phrase_fb = "written fee proposal approved before paid work begins"
    fb_5x = {"summary": "5x", "items": [f"A {phrase_fb}.", f"B {phrase_fb}.", f"C {phrase_fb}.", f"D {phrase_fb}.", f"E {phrase_fb}."]}
    fb_4x = {"summary": "4x", "items": [f"A {phrase_fb}.", f"B {phrase_fb}.", f"C {phrase_fb}.", f"D {phrase_fb}."]}
    fb_6x = {"summary": "6x", "items": [f"A {phrase_fb}.", f"B {phrase_fb}.", f"C {phrase_fb}.", f"D {phrase_fb}.", f"E {phrase_fb}.", f"F {phrase_fb}."]}
    prompts_fb: list[str] = []
    fb_queue = [json.dumps(fb_5x), json.dumps(fb_4x), json.dumps(fb_6x)]

    def _fake_urlopen_fb(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        prompts_fb.append(body["messages"][1]["content"])
        return _FakeHTTPResp({"choices": [{"message": {"content": fb_queue.pop(0)}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen_fb)
    with _shims():
        node_fb = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(state_l3),
            field_id="L2-101",
            field_name="search_intent_map",
            output_type="json",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Return valid JSON.",
            dynamic_prompt="Draft intent map.",
            is_deterministic=False,
        )
        out_fb = node_fb.run_column().data

    assert len(prompts_fb) == 3
    assert out_fb["fields"]["L2-101"] == fb_4x
