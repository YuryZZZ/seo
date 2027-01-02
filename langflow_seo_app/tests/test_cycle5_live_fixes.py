"""Cycle 5 live-fix regression tests: positive-only brief scoping, HGCRA s.108(2)(d), fragment repair, and node isolation."""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.run_flows import _DataShim, _shims
from langflow_seo_app.run_remote_langflow_chain import DEFAULT_BRIEF_TWEAKS
from langflow_seo_app.shared.html5_renderer import render_deliverable, repair_internal_fragment_links
from langflow_seo_app.shared.html_seo_auditor import audit_html_deliverable
from langflow_seo_app.shared.text_hygiene import _check_hgcra_misstatements, check_factual_and_meta_leakage

NODES_DIR = REPO_ROOT / "langflow_seo_app" / "nodes"

LIVE_FAQ5_Q = (
    "The adjudicator's 28-day decision period runs from referral and can extend by up to 14 days on the "
    "referring party's consent alone \u2014 beyond that, when must both parties agree, and how does advisory "
    "support fit around that clock?"
)
LIVE_FAQ5_A = (
    "The adjudicator must decide within 28 days of referral, and that period can extend by up to 14 days on "
    "the referring party's consent alone. Beyond that 14-day extension, both parties must agree to a further "
    "extension. Our advisory does not stop that clock; it tells you what to do while it runs."
)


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


def _base_render_fields(extra_part6_md: str = "", faq_items: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    long_body = (
        "Specialist UK construction adjudication and JCT 2016/2024 contract advisory under HGCRA 1996 "
        "with fixed-scope fee proposals delivered after an initial confidential enquiry."
    )
    default_faqs = [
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
            "Submit your contract documents for a confidential review.\n\n" + extra_part6_md
        ).strip(),
        "L4-907": {"items": faq_items if faq_items is not None else default_faqs},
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


def test_default_brief_tweaks_uses_positive_scoping_without_nec_and_audit_stays_strict() -> None:
    serialized = " ".join(str(v) for v in DEFAULT_BRIEF_TWEAKS.values())
    assert "nec" not in serialized.lower()
    assert "JCT 2016/2024" in DEFAULT_BRIEF_TWEAKS["source_text"]
    assert "HGCRA 1996" in DEFAULT_BRIEF_TWEAKS["source_text"]

    # Scope contract purity in CrossSectionAuditNode must remain strict when brief excludes NEC
    with _shims():
        ns = _load_node_module("cross_section_audit_node.py")
        node = ns["CrossSectionAuditNode"]()
        fields = _base_render_fields()
        state = {
            "brief": {"source_text": "JCT 2016/2024 strictly limited to JCT (no NEC)."},
            "fields": {**fields, "L4-902": fields["L4-902"] + "\nAlso covers NEC4 Option A."},
        }
        node.upstream_data = _DataShim(state)
        out = node.run_audit().data
        checks = {c["check"]: c for c in out["fields"]["L6-501"]["items"]}
        assert checks["scope_contract_purity"]["status"] == "FAIL"


def test_hgcra_s108_2_d_all_four_implementations_pass_accurate_and_fail_misstatements() -> None:
    accurate_cases = [
        # Exact live FAQ[5] Q+A (both standalone and with domain trigger)
        f"{LIVE_FAQ5_Q}\n{LIVE_FAQ5_A}",
        f"Adjudication under HGCRA 1996:\n{LIVE_FAQ5_Q}\n{LIVE_FAQ5_A}",
        # Referring party consent alone ... beyond that, when must both parties agree (dash & comma variants)
        (
            "In HGCRA 1996 adjudication, the 28-day decision can extend by up to 14 days on the referring "
            "party's consent alone \u2014 beyond that, when must both parties agree?"
        ),
        (
            "In HGCRA 1996 adjudication, the 28-day decision can extend by up to 14 days on the referring "
            "party's consent alone, and beyond that both parties must agree to extend further."
        ),
        # Beyond that 14-day extension
        (
            "Under HGCRA 1996, a 14-day extension needs only the referring party's consent. "
            "Beyond that 14-day extension, both parties must agree to a further extension."
        ),
        # Multi-sentence distinguishing referring-party 14-day consent from further both-parties consent
        (
            "Under HGCRA 1996 s.108(2)(d), the referring party alone can consent to extending the 28-day "
            "adjudication decision by up to 14 days. Beyond that, both parties must agree to any further 14-day extension."
        ),
    ]
    misstatement_cases = [
        "Under HGCRA 1996, extending 28 days by up to 14 days requires both parties' consent.",
        "In adjudication, both parties must agree to any 14-day extension.",
        "Under HGCRA 1996, the adjudicator must decide within 28 days. Beyond that, extending by up to 14 days requires both parties' consent.",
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

        # Also check full CrossSectionAuditNode on live FAQ[5] item with HGCRA/adjudication grounded_heading
        fields = _base_render_fields()
        fields["L4-907"]["items"][5] = {
            "question": LIVE_FAQ5_Q,
            "answer": LIVE_FAQ5_A,
            "grounded_in": "L4-902",
            "grounded_heading": "HGCRA 1996 Statutory Adjudication Timetable",
        }
        aud_node.upstream_data = _DataShim({"brief": DEFAULT_BRIEF_TWEAKS, "fields": fields})
        aud_res = aud_node.run_audit().data
        cmap = {c["check"]: c for c in aud_res["fields"]["L6-501"]["items"]}
        assert cmap["factual_statutory_and_boilerplate_clean"]["status"] == "PASS", cmap["factual_statutory_and_boilerplate_clean"]

        # Shared check_factual_and_meta_leakage also passes
        assert check_factual_and_meta_leakage(f"HGCRA 1996 adjudication:\n{LIVE_FAQ5_Q}\n{LIVE_FAQ5_A}") == []


def test_fragment_repair_shared_renderer_and_standalone_node() -> None:
    fields_repaired = _base_render_fields(
        extra_part6_md=(
            "[See how the enquiry process works](#free-confidential-initial-enquiry) or "
            "[Book your review](#book-consultation) or "
            "[Review offer](#conversion-offer-stack) or "
            "[Jump to form](#request-review)."
        )
    )
    fields_unknown = _base_render_fields(
        extra_part6_md=(
            "[See how the enquiry process works](#free-confidential-initial-enquiry) and "
            "[Broken unknown anchor](#totally-unknown-xyz)."
        )
    )

    # 1. Shared html5_renderer.render_deliverable
    res_ok = render_deliverable(fields_repaired, site_base_url="https://costsandcontracts.co.uk", analysis_date="2027-01-01")
    html_ok = res_ok["html"]
    assert 'id="the-free-confidential-initial-enquiry"' in html_ok
    assert 'href="#the-free-confidential-initial-enquiry"' in html_ok
    assert 'href="#free-confidential-initial-enquiry"' not in html_ok
    assert 'href="#request-review"' in html_ok
    assert 'href="#book-consultation"' not in html_ok
    assert 'href="#conversion-offer-stack"' in html_ok
    aud_ok = audit_html_deliverable(html_ok, res_ok["markdown"])
    assert aud_ok["broken_fragment_links"] == []
    assert aud_ok["passed"] is True

    res_bad = render_deliverable(fields_unknown, site_base_url="https://costsandcontracts.co.uk", analysis_date="2027-01-01")
    assert 'href="#the-free-confidential-initial-enquiry"' in res_bad["html"]
    assert 'href="#totally-unknown-xyz"' in res_bad["html"]
    aud_bad = audit_html_deliverable(res_bad["html"], res_bad["markdown"])
    assert aud_bad["passed"] is False
    assert aud_bad["broken_fragment_links"] == ["totally-unknown-xyz"]

    # Direct helper check: CTA fallback does not trigger when #request-review is absent from DOM
    raw_no_form = '<html><body><h2 id="overview">Overview</h2><a href="#book-consultation">Book</a></body></html>'
    rep_no_form, _ = repair_internal_fragment_links(raw_no_form)
    assert 'href="#book-consultation"' in rep_no_form

    # 2. Standalone nodes/html5_render_node.py
    with _shims():
        rns = _load_node_module("html5_render_node.py")

        n_ok = rns["HTML5RenderNode"]()
        n_ok.upstream_data = _DataShim({"brief": DEFAULT_BRIEF_TWEAKS, "fields": fields_repaired})
        out_ok = n_ok.render_page().data
        node_html_ok = out_ok["rendered"]["html"]
        assert 'href="#the-free-confidential-initial-enquiry"' in node_html_ok
        assert 'href="#free-confidential-initial-enquiry"' not in node_html_ok
        assert 'href="#book-consultation"' not in node_html_ok
        assert 'href="#request-review"' in node_html_ok
        assert 'href="#conversion-offer-stack"' in node_html_ok
        assert out_ok["html_audit"]["broken_fragment_links"] == []
        assert out_ok["html_audit"]["passed"] is True

        n_bad = rns["HTML5RenderNode"]()
        n_bad.upstream_data = _DataShim({"brief": DEFAULT_BRIEF_TWEAKS, "fields": fields_unknown})
        out_bad = n_bad.render_page().data
        assert 'href="#the-free-confidential-initial-enquiry"' in out_bad["rendered"]["html"]
        assert 'href="#totally-unknown-xyz"' in out_bad["rendered"]["html"]
        assert out_bad["html_audit"]["passed"] is False
        assert out_bad["html_audit"]["broken_fragment_links"] == ["totally-unknown-xyz"]


@pytest.mark.parametrize(
    "node_filename",
    [
        "cross_section_audit_node.py",
        "column_llm_node.py",
        "faq_deep_node.py",
        "html5_render_node.py",
    ],
)
def test_edited_nodes_have_zero_langflow_seo_app_imports_and_preserve_b64_decoding(node_filename: str) -> None:
    path = NODES_DIR / node_filename
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("langflow_seo_app"), f"{node_filename} imports {node.module}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("langflow_seo_app"), f"{node_filename} imports {alias.name}"
    if node_filename != "html5_render_node.py":
        assert "b64:" in source
        assert "strict=False" in source
