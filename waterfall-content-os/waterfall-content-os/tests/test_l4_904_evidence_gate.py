"""Tests for l4_904_evidence_gate.py (Deterministic L4-904 & L6-501/L6-502 Evidence Sufficiency & Grounding Gate, TASK-269)."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

WATERFALL_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SCRIPT_PATH = WATERFALL_SCRIPTS / "l4_904_evidence_gate.py"
if str(WATERFALL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(WATERFALL_SCRIPTS))

import l4_904_evidence_gate as gate  # noqa: E402


def _rich_local_service_evidence() -> list[dict[str, Any]]:
    return [
        {
            "evidence_id": "ev_cred_1",
            "category": "credential",
            "statement": "All heating engineers are Gas Safe registered (ID 548921) and NICEIC accredited.",
            "source": "https://example.invalid/about/accreditations",
        },
        {
            "evidence_id": "ev_meas_2",
            "category": "measurement",
            "statement": "Average emergency call-out response time across Surrey is 47 minutes across 412 jobs in 2025.",
            "source": "Internal Dispatch Log Q1-Q4 2025",
        },
        {
            "evidence_id": "ev_rev_3",
            "category": "testimonial",
            "statement": "Rated 4.9 stars across 318 verified homeowner reviews on Trustpilot.",
            "source": "https://uk.trustpilot.com/review/example.invalid",
        },
    ]


def _grounded_draft_text() -> str:
    return (
        "## First-Party Proof & Verified Track Record\n\n"
        "Every heating engineer dispatched on site is Gas Safe registered (ID 548921) and NICEIC accredited "
        "(see example.invalid/about/accreditations). Across 412 completed jobs in 2025, our Internal Dispatch Log "
        "measured an average emergency response time of 47 minutes across Surrey. Homeowners also rate our "
        "service 4.9 stars across 318 verified reviews on Trustpilot.\n"
    )


def test_empty_or_insufficient_evidence_triggers_blocked_and_below_bar() -> None:
    empty_res = gate.evaluate_evidence_readiness([], site_type="local_service")
    assert empty_res["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert empty_res["l6_501_status"] == "FAIL"
    assert empty_res["l6_501_score"] <= 69.9
    assert empty_res["l6_502_status"] == "BLOCKED"
    assert empty_res["l6_502_status"] != "PUBLISHED"
    assert len(empty_res["actionable_gaps"]) >= 2
    assert all(g["interview_prompt"] for g in empty_res["actionable_gaps"])

    # Only 2 items -> still insufficient
    two_res = gate.evaluate_evidence_readiness(_rich_local_service_evidence()[:2], site_type="local_service")
    assert two_res["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert two_res["l6_501_status"] == "FAIL"
    assert two_res["l6_501_score"] <= 69.9
    assert two_res["l6_502_status"] == "BLOCKED"


def test_duplicates_and_missing_sources_do_not_bypass_minimum_count() -> None:
    duplicated_and_bad = [
        {"statement": "We are Gas Safe registered engineers in Kent.", "source": "https://ex.invalid/about"},
        {"statement": "We are Gas Safe registered engineers in Kent.", "source": "https://ex.invalid/about"},
        {"statement": "Rated 4.9 stars on Trustpilot by local clients.", "source": ""},
        {"statement": "TODO insert case study metric here", "source": "Internal CRM"},
        {"statement": "SOC 2 Type II certified cloud infrastructure.", "source": "Audit PDF", "verified": False},
    ]
    res = gate.evaluate_evidence_readiness(duplicated_and_bad, site_type="local_service")
    assert res["evidence_summary"]["verified_count"] == 1
    assert res["evidence_summary"]["rejected_count"] == 4
    reasons = {r["reason"] for r in res["rejected_items"]}
    assert reasons == {"duplicate", "missing_source", "placeholder_statement", "unverified"}
    assert res["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert res["l6_502_status"] == "BLOCKED"


def test_single_category_fails_diversity_and_produces_site_type_interview_prompts() -> None:
    same_cat = [
        {"category": "testimonial", "statement": "Rated 4.9 stars on Trustpilot from 200 customers.", "source": "Trustpilot"},
        {"category": "testimonial", "statement": "Rated 4.8 stars on Google Reviews across 150 buyers.", "source": "Google Reviews"},
        {"category": "testimonial", "statement": "Rated 5.0 stars on G2 Enterprise Grid in Q4 2025.", "source": "G2 Crowd"},
    ]
    res = gate.evaluate_evidence_readiness(same_cat, site_type="b2b_saas")
    assert res["evidence_summary"]["verified_count"] == 3
    assert res["evidence_summary"]["diversity_count"] == 1
    assert res["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert res["l6_501_status"] == "FAIL"
    assert res["l6_501_score"] <= 69.9
    assert res["l6_502_status"] == "BLOCKED"
    gap_types = {g["gap_type"] for g in res["actionable_gaps"]}
    assert "missing_category_diversity" in gap_types
    # b2b_saas top missing categories should include measurement / case_study
    gap_cats = {g["category"] for g in res["actionable_gaps"]}
    assert "measurement" in gap_cats


def test_sufficient_diverse_evidence_passes_pre_generation_and_never_publishes() -> None:
    res = gate.evaluate_evidence_readiness(_rich_local_service_evidence(), site_type="local_service")
    assert res["l4_904_status"] == "PASS"
    assert res["l6_501_status"] == "PASS"
    assert res["l6_501_score"] >= 95.0
    assert res["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"
    assert res["l6_502_status"] != "PUBLISHED"
    assert res["draft_grounding"]["evaluated"] is False
    assert res["zero_gcp"] is True


def test_grounded_draft_prose_passes_all_gates() -> None:
    res = gate.evaluate_evidence_readiness(
        _rich_local_service_evidence(),
        site_type="local_service",
        draft_text=_grounded_draft_text(),
    )
    assert res["l4_904_status"] == "PASS"
    assert res["l6_501_status"] == "PASS"
    assert res["l6_501_score"] >= 95.0
    assert res["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"
    assert res["draft_grounding"]["evaluated"] is True
    assert res["draft_grounding"]["grounded_evidence_count"] == 3
    assert res["draft_grounding"]["placeholder_flags"] == []
    assert res["draft_grounding"]["ungrounded_claim_flags"] == []


def test_draft_with_placeholder_or_fabricated_stats_blocks_publish_gate() -> None:
    # 1. Placeholder marker inside otherwise grounded draft
    bad_placeholder = _grounded_draft_text() + "\n[INSERT additional client case study here]\n"
    r_ph = gate.evaluate_evidence_readiness(
        _rich_local_service_evidence(),
        site_type="local_service",
        draft_text=bad_placeholder,
    )
    assert "BRACKET_INSERT" in r_ph["draft_grounding"]["placeholder_flags"]
    assert r_ph["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert r_ph["l6_501_status"] == "FAIL"
    assert r_ph["l6_501_score"] <= 69.9
    assert r_ph["l6_502_status"] == "BLOCKED"

    # 2. Fabricated unsourced percentage & award claim
    bad_stats = (
        _grounded_draft_text()
        + "\nWe are an award-winning team delivering 87% lower boiler bills with 99.99% uptime guaranteed.\n"
    )
    r_st = gate.evaluate_evidence_readiness(
        _rich_local_service_evidence(),
        site_type="local_service",
        draft_text=bad_stats,
    )
    assert len(r_st["draft_grounding"]["ungrounded_claim_flags"]) >= 2
    assert r_st["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert r_st["l6_501_status"] == "FAIL"
    assert r_st["l6_501_score"] <= 69.9
    assert r_st["l6_502_status"] == "BLOCKED"
    assert any(g["gap_type"] == "ungrounded_claim" for g in r_st["actionable_gaps"])

    # 3. Draft that completely ignores all supplied evidence
    ungrounded_draft = "Boilers require annual servicing to remain safe and energy efficient throughout winter."
    r_ug = gate.evaluate_evidence_readiness(
        _rich_local_service_evidence(),
        site_type="local_service",
        draft_text=ungrounded_draft,
    )
    assert r_ug["draft_grounding"]["grounded_evidence_count"] == 0
    assert r_ug["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert r_ug["l6_502_status"] == "BLOCKED"
    assert any(g["gap_type"] == "low_draft_grounding_overlap" for g in r_ug["actionable_gaps"])


def test_wrapper_dict_and_cli_json_roundtrip_and_non_finite_rejection(tmp_path: Path) -> None:
    ev_file = tmp_path / "evidence.json"
    ev_file.write_text(
        json.dumps({"first_party_evidence": _rich_local_service_evidence()}, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    draft_file = tmp_path / "draft.md"
    draft_file.write_text(_grounded_draft_text(), encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--evidence-file",
            str(ev_file),
            "--site-type",
            "local_service",
            "--draft-file",
            str(draft_file),
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"CLI failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    payload = json.loads(proc.stdout)
    assert payload["l4_904_status"] == "PASS"
    assert payload["l6_501_status"] == "PASS"
    assert payload["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"
    assert payload["evaluated_at_utc"].endswith("Z")

    # Non-finite JSON evidence file rejected with exit 2
    bad_ev = tmp_path / "bad_nan.json"
    bad_ev.write_text('{"first_party_evidence": [{"statement": "ok", "score": NaN}]}', encoding="utf-8")
    bad_proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--evidence-file", str(bad_ev), "--json"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert bad_proc.returncode == 2
    assert json.loads(bad_proc.stdout)["ok"] is False

    # Traversal path rejected with exit 2
    trav_proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--evidence-file", "../escape.json", "--json"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert trav_proc.returncode == 2


def test_script_ast_hygiene_zero_utcnow_and_strict_json() -> None:
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"), filename=str(SCRIPT_PATH))
    dumps_count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
            pytest.fail(f"Deprecated .{node.attr} found at line {node.lineno}")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("dump", "dumps")
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "json"
        ):
            dumps_count += 1
            has_strict = any(
                kw.arg == "allow_nan" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                for kw in node.keywords
            )
            assert has_strict, f"json.{node.func.attr} at line {node.lineno} missing allow_nan=False"
    assert dumps_count >= 2
