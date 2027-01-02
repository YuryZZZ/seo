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
