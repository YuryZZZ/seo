"""Cycle 7 live-fix regression tests: L4-907[6] HGCRA two-part interrogative, boilerplate strictness, Anthropic dispatch, and node purity."""
from __future__ import annotations

import ast
import base64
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
from langflow_seo_app.shared.text_hygiene import _check_hgcra_misstatements, check_factual_and_meta_leakage

NODES_DIR = REPO_ROOT / "langflow_seo_app" / "nodes"

LIVE_C6_FAQ6_Q = (
    "How can the adjudication decision period be extended under HGCRA 1996 \u2014 "
    "when is only the referring party's consent needed for up to 14 days, "
    "and when do both parties have to agree?"
)
LIVE_C6_FAQ6_A = (
    "Under HGCRA 1996 section 108(2)(d), the 28-day decision period may be extended by up to 14 days with "
    "the referring party's consent alone. An extension beyond 14 days requires the agreement of both the "
    "referring party and the responding party. A 7-day response or reply window is not statutory; it is "
    "typically set by the adjudicator's directions. The distinction matters in a live adjudication because "
    "it determines whose consent is needed to secure an extension inside the statutory period."
)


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


def _base_audit_fields() -> dict[str, Any]:
    long_body = (
        "Specialist UK construction adjudication and JCT 2016/2024 contract advisory under HGCRA 1996 "
        "with fixed-scope fee proposals delivered after an initial confidential enquiry."
    )
    faqs = [
        {
            "question": f"How does JCT 2016/2024 review step {i} work under HGCRA 1996?",
            "answer": f"Step {i} details our adjudication and contract review process. {long_body}",
            "grounded_in": f"L4-90{(i % 6) + 1}",
        }
        for i in range(1, 11)
    ]
    return {
        "L1-007": "https://costsandcontracts.co.uk",
        "L3-904": {
            "headline": "UK Construction Adjudication Advisory",
            "subheadline": "Specialist JCT 2016/2024 and HGCRA 1996 support.",
            "primary_cta": "Request Free Initial Review",
        },
        "L3-905": {
            "summary": "Quote-driven fixed-scope adjudication tiers.",
            "core_offer": "Free confidential initial enquiry before any paid engagement.",
            "risk_reversal_guarantee": "Written fixed-scope fee proposal before any paid instruction.",
        },
        "L4-301": "UK Construction Adjudication Advisory | Costs & Contracts",
        "L4-302": "Specialist UK construction adjudication and JCT 2016/2024 contract advisory under HGCRA 1996 with quote-driven fixed-scope tiers.",
        "L4-303": "uk-construction-adjudication",
        "L4-901": "## Part 01: Overview\n\n### Statutory Timetable\n\n" + long_body,
        "L4-902": "## Part 02: Core Scope\n\n### JCT 2016 and 2024 Notices\n\n" + long_body,
        "L4-903": "## Part 03: Process & Engagement\n\n### Referral and Response\n\n" + long_body,
        "L4-904": "## Part 04: Methodology & Pricing Criteria\n\n### Fixed-Scope Tiers\n\n" + long_body,
        "L4-905": "## Part 05: Pitfalls & Boundaries\n\n### Notice Timing Risks\n\n" + long_body,
        "L4-906": (
            "## Part 06: Next Steps\n\n### The Free Confidential Initial Enquiry\n\n"
            "Submit your contract documents for a confidential review."
        ),
        "L4-907": {"items": faqs},
        "L4-910": {
            "json_ld": {
                "@context": "https://schema.org",
                "@graph": [
                    {"@type": "Organization", "@id": "https://costsandcontracts.co.uk/#organization", "name": "Costs & Contracts"},
                    {"@type": "WebPage", "@id": "https://costsandcontracts.co.uk/uk-construction-adjudication#webpage"},
                ],
            }
        },
    }


def test_edited_nodes_have_zero_langflow_seo_app_imports_and_preserve_b64_strict_false() -> None:
    for fname in ("column_llm_node.py", "cross_section_audit_node.py", "faq_deep_node.py"):
        src = (NODES_DIR / fname).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("langflow_seo_app"), f"{fname} imported {node.module}"
                assert node.level == 0, f"{fname} has relative import level={node.level}"
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("langflow_seo_app"), f"{fname} imported {alias.name}"
        assert "b64:" in src, f"{fname} missing b64: state decoding"
        assert "strict=False" in src, f"{fname} missing json.loads(..., strict=False)"


def test_hgcra_two_part_interrogative_passes_and_misstatements_still_fail_across_all_four() -> None:
    accurate_cases = [
        f"{LIVE_C6_FAQ6_Q}\n{LIVE_C6_FAQ6_A}",
        f"Adjudication under HGCRA 1996:\n{LIVE_C6_FAQ6_Q}",
        (
            "Under HGCRA 1996, when is only the referring party's consent needed for up to 14 days, "
            "and how do both parties agree to an extension?"
        ),
        (
            "Under HGCRA 1996, when is only the referring party's consent needed for up to 14 days "
            "and where must both parties' consent be recorded?"
        ),
    ]
    misstatement_cases = [
        "Under HGCRA 1996, extending 28 days by up to 14 days requires both parties' consent.",
        "In adjudication, both parties must agree to any 14-day extension.",
        "Under HGCRA 1996, when is a 14-day extension subject to both parties' consent?",
        "Under HGCRA 1996, extending by up to 14 days requires both parties' agreement and when missed the decision lapses.",
        "Under HGCRA 1996, extending the 28-day period by 14 days requires mutual consent, and when both parties disagree no extension occurs.",
    ]

    with _shims():
        col_ns = _load_node_module("column_llm_node.py")
        faq_ns = _load_node_module("faq_deep_node.py")
        aud_ns = _load_node_module("cross_section_audit_node.py")

        col_node = col_ns["ColumnLLMNode"]()
        aud_node = aud_ns["CrossSectionAuditNode"]()

        checkers = [
            ("shared/text_hygiene", _check_hgcra_misstatements),
            ("nodes/column_llm_node", col_node._check_hgcra_misstatements),
            ("nodes/faq_deep_node", faq_ns["_check_hgcra_misstatements"]),
            ("nodes/cross_section_audit_node", aud_node._check_hgcra_misstatements),
        ]

        for name, fn in checkers:
            for sample in accurate_cases:
                errs = fn(sample)
                assert errs == [], f"{name} falsely flagged accurate HGCRA text: {sample!r} -> {errs}"
            for bad in misstatement_cases:
                errs = fn(bad)
                assert any("VAL_HGCRA_STATUTORY_MISSTATEMENT" in e for e in errs), (
                    f"{name} missed genuine HGCRA misstatement: {bad!r} -> {errs}"
                )

        # Verbatim Cycle 6 L4-907[6] (index 6) passes full CrossSectionAuditNode and shared check_factual_and_meta_leakage
        fields = _base_audit_fields()
        fields["L4-907"]["items"][6] = {
            "question": LIVE_C6_FAQ6_Q,
            "answer": LIVE_C6_FAQ6_A,
            "grounded_in": "L4-903",
            "grounded_heading": "HGCRA 1996 Statutory Adjudication Timetable",
        }
        aud_node.upstream_data = _DataShim({"brief": DEFAULT_BRIEF_TWEAKS, "fields": fields})
        aud_res = aud_node.run_audit().data
        cmap = {c["check"]: c for c in aud_res["fields"]["L6-501"]["items"]}
        assert cmap["factual_statutory_and_boilerplate_clean"]["status"] == "PASS", cmap["factual_statutory_and_boilerplate_clean"]
        assert check_factual_and_meta_leakage(f"{LIVE_C6_FAQ6_Q}\n{LIVE_C6_FAQ6_A}") == []


def test_l3_905_cta_ladder_5x_boilerplate_still_fails_cross_section_audit() -> None:
    repeated_cta = "Request a free confidential initial enquiry and written fee proposal"
    fields = _base_audit_fields()
    fields["L3-905"] = {
        "summary": "Quote-driven fixed-scope adjudication tiers.",
        "core_offer": "Free confidential initial enquiry before any paid engagement.",
        "risk_reversal_guarantee": "Written fixed-scope fee proposal before any paid instruction.",
        "cta_ladder": [
            {"stage": f"step_{i}", "label": repeated_cta}
            for i in range(1, 6)
        ],
    }

    with _shims():
        aud_ns = _load_node_module("cross_section_audit_node.py")
        aud_node = aud_ns["CrossSectionAuditNode"]()
        aud_node.upstream_data = None
        raw_json = json.dumps({"brief": DEFAULT_BRIEF_TWEAKS, "fields": fields})
        aud_node.upstream_state_json = "b64:" + base64.b64encode(raw_json.encode("utf-8")).decode("ascii")
        aud_res = aud_node.run_audit().data
        audit_out = aud_res["fields"]["L6-501"]
        cmap = {c["check"]: c for c in audit_out["items"]}
        assert audit_out["status"] == "FAIL"
        assert cmap["factual_statutory_and_boilerplate_clean"]["status"] == "FAIL"
        assert "VAL_BOILERPLATE_REPETITION" in cmap["factual_statutory_and_boilerplate_clean"]["detail"]


def test_column_llm_node_claude_sonnet_5_6_anthropic_dispatch_and_banned_haiku(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "  test-anth-key\n")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("STATELESS_LLM_PROXY_URL", raising=False)
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)
    monkeypatch.delenv("SEO_LANGFUSE_HOST", raising=False)

    captured: list[dict[str, Any]] = []

    class _FakeResp(io.BytesIO):
        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def _fake_urlopen(req: urllib.request.Request, timeout: int = 0) -> _FakeResp:
        hdrs = {k.lower(): v for k, v in req.header_items()}
        body = json.loads(req.data.decode("utf-8"))
        captured.append({"url": req.full_url, "headers": hdrs, "body": body, "timeout": timeout})
        if req.full_url == "https://api.anthropic.com/v1/messages":
            payload = {
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "text", "text": '{"headline": "UK Adjudication", '},
                    {"type": "text", "text": '"cta": "Request Free Review"}'},
                ],
            }
        else:
            payload = {"choices": [{"message": {"content": '{"via": "proxy"}'}}]}
        return _FakeResp(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    with _shims():
        col_ns = _load_node_module("column_llm_node.py")
        node = col_ns["ColumnLLMNode"]()
        node.field_id = "L5-903"
        node.field_name = "conversion_strategy"
        node.output_type = "json"
        node.model_name = "claude-sonnet-5-6"
        node.fallback_model = "deepseek-chat"
        node.system_instruction = "Produce structured JSON conversion guidance."
        node.dynamic_prompt = "Draft conversion guidance for {{keyword}}."
        node.is_deterministic = False
        node.upstream_data = _DataShim({"brief": DEFAULT_BRIEF_TWEAKS, "fields": {}})

        res = node.run_column().data
        assert res["model_used"]["L5-903"] == "claude-sonnet-5-6"
        assert res["fields"]["L5-903"] == {"headline": "UK Adjudication", "cta": "Request Free Review"}

        assert len(captured) == 1
        call = captured[0]
        assert call["url"] == "https://api.anthropic.com/v1/messages"
        assert call["headers"]["x-api-key"] == "test-anth-key"
        assert call["headers"]["anthropic-version"] == "2023-06-01"
        assert call["headers"]["content-type"] == "application/json"
        assert call["body"]["model"] == "claude-sonnet-5-6"
        assert call["body"]["max_tokens"] == 32768
        assert isinstance(call["body"]["system"], str) and call["body"]["system"]
        assert call["body"]["messages"][0]["role"] == "user"

        # Proxy fallback for claude-sonnet-5-6 when ANTHROPIC_API_KEY is absent parses OpenAI choices cleanly
        captured.clear()
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.setenv("STATELESS_LLM_PROXY_URL", "https://proxy.example.invalid")
        res_proxy = node.run_column().data
        assert res_proxy["fields"]["L5-903"] == {"via": "proxy"}
        assert captured[0]["url"] == "https://proxy.example.invalid/v1/chat/completions"

        # Banned claude-haiku-5-5 must still be rejected
        bad_node = col_ns["ColumnLLMNode"]()
        bad_node.field_id = "L5-904"
        bad_node.field_name = "cta"
        bad_node.output_type = "json"
        bad_node.model_name = "claude-haiku-5-5"
        bad_node.fallback_model = "claude-sonnet-5-6"
        bad_node.system_instruction = "Return JSON."
        bad_node.dynamic_prompt = "Draft CTA."
        bad_node.is_deterministic = False
        bad_node.upstream_data = _DataShim({"brief": DEFAULT_BRIEF_TWEAKS, "fields": {}})
        with pytest.raises(ValueError, match="Unapproved model blocked"):
            bad_node.run_column()
