"""TASK-124: research-brief freshness provenance, stale-brief gate, L1-902 date grounding."""
from __future__ import annotations

import os
import sys
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

WATERFALL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = WATERFALL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_enterprise_waterfall_7stage as wf  # noqa: E402


def _utc_days_ago(days: int) -> str:
    return (
        datetime.now(timezone.utc) - timedelta(days=days)
    ).replace(microsecond=0).isoformat()


def _brief(keyword: str, generated_at: str | None) -> dict:
    brief = {
        "schema_version": "4.8",
        "keyword": keyword,
        "own_domain": "example.com",
        "data_completeness": {
            "serp": True,
            "competitor_pages": True,
            "owned_metrics": True,
            "ai_citations": True,
        },
        "missing_data": [],
    }
    if generated_at is not None:
        brief["generated_at"] = generated_at
    return brief


def test_freshness_statuses_and_parsing() -> None:
    reference = date(2026, 12, 29)
    fresh = wf._research_brief_freshness(
        {"generated_at": "2026-12-20T10:15:30+00:00"},
        reference_date=reference,
    )
    assert fresh["status"] == "FRESH"
    assert fresh["age_days"] == 9
    assert fresh["stale"] is False

    stale = wf._research_brief_freshness(
        {"generated_at": "2026-11-01T10:15:30Z"},
        reference_date=reference,
        max_age_days=30,
    )
    assert stale["status"] == "STALE"
    assert stale["age_days"] == 58
    assert stale["stale"] is True

    date_only = wf._research_brief_freshness(
        {"generated_at": "2026-12-29"},
        reference_date=reference,
    )
    assert date_only["status"] == "FRESH"
    assert date_only["age_days"] == 0

    unknown = wf._research_brief_freshness({}, reference_date=reference)
    assert unknown["status"] == "UNKNOWN"
    assert unknown["age_days"] is None
    assert unknown["stale"] is False

    malformed = wf._research_brief_freshness(
        {"generated_at": "not-a-timestamp"}, reference_date=reference
    )
    assert malformed["status"] == "UNKNOWN"

    future = wf._research_brief_freshness(
        {"generated_at": "2027-01-05T00:00:00+00:00"},
        reference_date=reference,
    )
    assert future["status"] == "FUTURE"
    assert future["age_days"] < 0
    assert future["stale"] is False


def test_research_gate_blocks_stale_brief_and_honours_overrides() -> None:
    keyword = "solar panel grants"
    stale_brief = _brief(keyword, "2026-11-01T00:00:00+00:00")
    inputs = {"research_brief": stale_brief, "keyword": keyword}
    reason = wf.check_research_brief_gate(
        "L2-101",
        inputs,
        require_brief=True,
        reference_date=date(2026, 12, 29),
    )
    assert reason is not None
    assert reason.startswith("INSUFFICIENT_DATA: research_brief stale:")
    assert "age_days=58" in reason
    assert "max_age_days=30" in reason

    with mock.patch.dict(os.environ, {"WATERFALL_ALLOW_STALE_RESEARCH_BRIEF": "true"}):
        assert (
            wf.check_research_brief_gate(
                "L2-101",
                inputs,
                require_brief=True,
                reference_date=date(2026, 12, 29),
            )
            is None
        )
    with mock.patch.dict(os.environ, {"WATERFALL_RESEARCH_BRIEF_MAX_AGE_DAYS": "60"}):
        assert (
            wf.check_research_brief_gate(
                "L2-101",
                inputs,
                require_brief=True,
                reference_date=date(2026, 12, 29),
            )
            is None
        )

    fresh_brief = _brief(keyword, "2026-12-20T00:00:00+00:00")
    assert (
        wf.check_research_brief_gate(
            "L2-101",
            {"research_brief": fresh_brief, "keyword": keyword},
            require_brief=True,
            reference_date=date(2026, 12, 29),
        )
        is None
    )

    # Unparseable/absent timestamps stay legacy-safe: unknown is not stale.
    legacy_brief = _brief(keyword, None)
    assert (
        wf.check_research_brief_gate(
            "L2-101",
            {"research_brief": legacy_brief, "keyword": keyword},
            require_brief=True,
            reference_date=date(2026, 12, 29),
        )
        is None
    )


def test_l1_902_update_window_uses_brief_generated_at_with_fallback() -> None:
    generated_at = "2026-12-09T08:00:00+00:00"
    state = wf.init_pipeline_state(
        content_type="main_service_page",
        keyword="boiler replacement",
        analysis_date="2026-12-29",
        initial_inputs={
            "research_brief": _brief("boiler replacement", generated_at),
        },
    )
    tag = state["google_update_window"]
    assert tag["analysis_date"] == "2026-12-09"
    assert "analysis_date_source" not in tag
    assert "research_brief_generated_at" not in tag
    assert state["google_update_window_analysis_date_source"] == "research_brief.generated_at"
    assert state["google_update_window_research_brief_generated_at"] == generated_at
    assert state["analysis_date"] == "2026-12-29"

    fallback_state = wf.init_pipeline_state(
        content_type="main_service_page",
        keyword="boiler replacement",
        analysis_date="2026-12-29",
        initial_inputs={
            "research_brief": _brief("boiler replacement", None),
        },
    )
    fallback_tag = fallback_state["google_update_window"]
    assert fallback_tag["analysis_date"] == "2026-12-29"
    assert fallback_state["google_update_window_analysis_date_source"] == "runtime_analysis_date"
    assert "google_update_window_research_brief_generated_at" not in fallback_state


def test_l1_902_deterministic_tool_reads_brief_date_when_state_has_no_tag() -> None:
    bundle = wf.load_enterprise_bundle()
    fdef = bundle["fields_by_id"]["L1-902"]
    state = {
        "keyword": "boiler replacement",
        "location": "Global",
        "content_type": "main_service_page",
        "analysis_date": "2026-12-29",
        "research_brief": _brief("boiler replacement", "2026-12-09T08:00:00+00:00"),
        "initial_inputs": {},
        "fields": {},
    }
    tag = wf.execute_deterministic_tool_node(fdef, state)
    assert tag["analysis_date"] == "2026-12-09"
    assert "analysis_date_source" not in tag
    assert state["google_update_window_analysis_date_source"] == "research_brief.generated_at"
    assert state["google_update_window"] == tag


def test_research_brief_meta_and_pipeline_result_expose_freshness() -> None:
    generated_at = _utc_days_ago(2)
    brief = _brief("fresh keyword", generated_at)
    state = wf.init_pipeline_state(
        content_type="main_service_page",
        keyword="fresh keyword",
        initial_inputs={"research_brief": brief},
    )
    _ctx_by_id, ctx_by_name = wf._state_context_maps(state)
    freshness = ctx_by_name["research_brief_meta"]["freshness"]
    assert freshness["status"] == "FRESH"
    assert freshness["generated_at"] == generated_at
    assert freshness["age_days"] == 2

    result = wf.run_pipeline(
        content_type="main_service_page",
        keyword="fresh keyword",
        analysis_date="2026-12-29",
        initial_inputs={"research_brief": brief},
        start_stage=1,
        end_stage=1,
        dry_run=True,
    )
    assert result["status"] == "PASS"
    assert result["research_brief_freshness"]["status"] == "FRESH"
    assert result["research_brief_freshness"]["age_days"] == 2
    assert (
        result["google_update_window_provenance"]["analysis_date_source"]
        == "research_brief.generated_at"
    )
    assert "analysis_date_source" not in result["google_update_window"]


def test_l1_902_tag_does_not_add_contract_foreign_provenance_fields() -> None:
    spec = json.loads(
        (
            WATERFALL_ROOT
            / "data"
            / "imports"
            / "enterprise_v2"
            / "full_v3_clean_60col_production_spec.json"
        ).read_text(encoding="utf-8")
    )
    column = next(c for c in spec["columns"] if c["field_id"] == "L1-902")
    properties = set(column["output_contract"]["json_schema"]["properties"])
    state = wf.init_pipeline_state(
        content_type="main_service_page",
        keyword="contract-safe tag",
        initial_inputs={
            "research_brief": _brief("contract-safe tag", "2026-12-09T08:00:00+00:00")
        },
    )
    tag = state["google_update_window"]
    assert set(tag).issubset(properties)
    assert "analysis_date_source" not in tag
    assert "research_brief_generated_at" not in tag


def test_stale_brief_blocks_research_gated_column_in_stage_run() -> None:
    keyword = "boiler replacement"
    brief = _brief(keyword, _utc_days_ago(45))
    with mock.patch.dict(os.environ, {"WATERFALL_RESEARCH_BRIEF_MAX_AGE_DAYS": "30"}):
        state = wf.init_pipeline_state(
            content_type="main_service_page",
            keyword=keyword,
            initial_inputs={"research_brief": brief},
        )
        res = wf.run_stage(
            2,
            state,
            dry_run=True,
            field_ids=["L2-101"],
            strict_research_gate=True,
            max_workers=1,
        )
    out = res["state"]["fields"]["L2-101"]
    assert isinstance(out, dict)
    assert out.get("status") == "INSUFFICIENT_DATA"
    assert "research_brief stale" in str(out.get("reason") or out.get("summary") or "")
    assert res["state"]["field_metadata"]["L2-101"]["execution_mode"] == "research_brief_gate_blocked"
