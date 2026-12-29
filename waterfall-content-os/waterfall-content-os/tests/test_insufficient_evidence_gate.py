"""Regression tests for the v4.8.13 INSUFFICIENT_EVIDENCE cap and non-Vertex fallback list."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _prose(words: int = 160, seed: str = "uk adjudication notice") -> str:
    base = (
        f"Under the UK Housing Grants Construction and Regeneration Act 1996, {seed} "
        "requires strict statutory timetables of 7 days for notice of adjudication and "
        "28 days for the adjudicator decision under section 108. "
    )
    out = []
    while len(" ".join(out).split()) < words:
        out.append(base)
    return " ".join(out)


def test_insufficient_evidence_caps_score_and_blocks_pass():
    scorer = _load("masterpiece_scorer")
    fields = {
        "L4-301": "Construction Final Account Dispute UK Guide",
        "L4-302": "Statutory adjudication timetables, JCT 2024 final account notice mechanics, and QS evidence packs.",
        "L4-303": "construction-final-account-dispute-uk",
        "L4-901": _prose(200, "part one"),
        "L4-902": _prose(200, "part two"),
        "L4-903": _prose(200, "part three"),
        "L4-904": "INSUFFICIENT_EVIDENCE",
        "L4-905": _prose(200, "part five"),
        "L4-906": _prose(200, "part six"),
        "L4-907": {"items": [{"question": "How long?", "answer": "28 days under HGCRA 1996 s.108."}]},
    }
    res = scorer.score_pipeline_output({"fields": fields, "defer_media": True})
    assert "L4-904" in res["missing_required_fields"]
    assert res["composite_score"] <= 69.9
    assert res["tier"] == "BELOW_BAR"


def test_insufficient_data_on_l4_part_caps_score():
    scorer = _load("masterpiece_scorer")
    fields = {
        "L4-301": "Construction Final Account Dispute UK Guide",
        "L4-302": "Statutory adjudication timetables and JCT 2024 final account notice mechanics.",
        "L4-303": "construction-final-account-dispute-uk",
        "L4-901": _prose(200, "part one"),
        "L4-902": "INSUFFICIENT_DATA: missing benchmark",
        "L4-903": _prose(200, "part three"),
        "L4-904": _prose(200, "part four"),
        "L4-905": _prose(200, "part five"),
        "L4-906": _prose(200, "part six"),
    }
    res = scorer.score_pipeline_output({"fields": fields, "defer_media": True})
    assert "L4-902" in res["missing_required_fields"]
    assert res["composite_score"] <= 69.9
    assert res["tier"] == "BELOW_BAR"


def test_audit_gates_and_no_vertex_in_default_selfcheck():
    runner = _load("run_enterprise_waterfall_7stage")
    findings = runner.audit_research_and_evidence_gates(
        {"L4-904": "INSUFFICIENT_EVIDENCE", "L4-905": "Too short prose."}
    )
    assert any("L4-904: INSUFFICIENT_EVIDENCE" in f for f in findings)
    assert any("L4-905: BELOW_MIN_WORDS" in f for f in findings)
    assert all("google/gemini" not in m for m in runner.DEFAULT_SELFCHECK_MODELS)


def test_l6_502_blocked_or_research_brief_gate_caps_score():
    scorer = _load("masterpiece_scorer")
    base_fields = {
        "L4-301": "Construction Final Account Dispute UK Guide",
        "L4-302": "Statutory adjudication timetables and JCT 2024 final account notice mechanics.",
        "L4-303": "construction-final-account-dispute-uk",
        "L4-901": _prose(200, "part one"),
        "L4-902": _prose(200, "part two"),
        "L4-903": _prose(200, "part three"),
        "L4-904": _prose(200, "part four"),
        "L4-905": _prose(200, "part five"),
        "L4-906": _prose(200, "part six"),
        "L4-907": {"items": [{"question": "How long?", "answer": "28 days under HGCRA 1996 s.108."}]},
        "L6-502": {"publish_status": "BLOCKED"},
    }
    res_blocked = scorer.score_pipeline_output({"fields": base_fields, "defer_media": True})
    assert res_blocked["composite_score"] <= 69.9
    assert res_blocked["tier"] == "BELOW_BAR"

    base_fields_ok = dict(base_fields)
    base_fields_ok["L6-502"] = {"publish_status": "AWAITING_HUMAN_REVIEW"}
    res_gate = scorer.score_pipeline_output(
        {
            "fields": base_fields_ok,
            "defer_media": True,
            "field_metadata": {
                "L2-901": {
                    "validation": {
                        "passed": False,
                        "errors": [{"rule_id": "RESEARCH_BRIEF_GATE", "canonical_rule_id": "RESEARCH_BRIEF_GATE"}],
                    }
                }
            },
        }
    )
    assert res_gate["composite_score"] <= 69.9
    assert res_gate["tier"] == "BELOW_BAR"
