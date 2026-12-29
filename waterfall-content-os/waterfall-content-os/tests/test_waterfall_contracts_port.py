"""Unit and validator-integration tests for the 60-column contracts port and contract_runtime."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = APP_ROOT / "scripts"
CONTRACTS_DIR = REPO_ROOT / "waterfall-contracts" / "contracts"
BRIEF_FIELDS_PATH = REPO_ROOT / "waterfall-contracts" / "spec" / "BRIEF_FIELDS.md"
HARNESS_PROMPT_PATH = REPO_ROOT / "waterfall-contracts" / "harness" / "prompt.py"
CLAUDE_VALIDATOR_PATH = REPO_ROOT / "scripts" / "claude_validate_waterfall_spec.py"
CONTRACTS_VALIDATOR_PATH = REPO_ROOT / "waterfall-contracts" / "scripts" / "validate_contracts.py"
PROD_SPEC_PATH = APP_ROOT / "data" / "imports" / "enterprise_v2" / "full_v3_clean_60col_production_spec.json"
ROOT_V48_SPEC_PATH = REPO_ROOT / "full_enterprise_waterfall_v4_8_audit_clean.json"


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


exporter = _load_module("wf_port_exporter", SCRIPTS_DIR / "export_full_v3_spec_json.py")
runtime = _load_module("wf_port_contract_runtime", SCRIPTS_DIR / "contract_runtime.py")
harness_prompt = _load_module("wf_port_harness_prompt", HARNESS_PROMPT_PATH)


@pytest.fixture(scope="module")
def fresh_export(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], Path]:
    out_path = tmp_path_factory.mktemp("fresh_contracts_export") / "fresh_export.json"
    prod_mtime_before = PROD_SPEC_PATH.stat().st_mtime_ns if PROD_SPEC_PATH.exists() else None
    root_mtime_before = ROOT_V48_SPEC_PATH.stat().st_mtime_ns if ROOT_V48_SPEC_PATH.exists() else None

    rc = exporter.main(["--output", str(out_path)])
    assert rc == 0
    assert out_path.is_file()

    if prod_mtime_before is not None:
        assert PROD_SPEC_PATH.stat().st_mtime_ns == prod_mtime_before
    if root_mtime_before is not None:
        assert ROOT_V48_SPEC_PATH.stat().st_mtime_ns == root_mtime_before

    data = json.loads(out_path.read_text(encoding="utf-8"))
    return data, out_path


@pytest.fixture(scope="module")
def cols_by_id(fresh_export: tuple[dict[str, Any], Path]) -> dict[str, dict[str, Any]]:
    spec, _ = fresh_export
    return {col["field_id"]: col for col in spec["columns"]}


# ---------------------------------------------------------------------------
# 1. Fresh export structure + both independent validators
# ---------------------------------------------------------------------------


def test_fresh_export_contains_60_input_and_output_contracts_and_preserves_structure(
    fresh_export: tuple[dict[str, Any], Path],
) -> None:
    spec, _ = fresh_export

    for required_top_key in (
        "$schema",
        "$id",
        "spec_version",
        "architecture_version",
        "spec_json_schema",
        "wiring_verification_audit",
        "database_postgresql_schema",
        "cloudrun_http_api_schemas",
        "excel_workbook_63col_schema",
        "compiled_deliverables_and_render_job_schemas",
        "langflow_v2_10node_graph_schema",
        "external_runtime_routing_config",
        "columns",
        "retired_columns",
        "contracts_applied",
    ):
        assert required_top_key in spec

    cols = spec["columns"]
    assert len(cols) == 60
    assert len(spec["retired_columns"]) == 176

    input_contracts = [
        c["input_contract"]
        for c in cols
        if isinstance(c.get("input_contract"), dict) and isinstance(c["input_contract"].get("reads"), list)
    ]
    output_contracts = [
        c["output_contract"]
        for c in cols
        if isinstance(c.get("output_contract"), dict)
        and c["output_contract"].get("output_type") == "json"
        and isinstance(c["output_contract"].get("json_schema"), dict)
        and "status" in c["output_contract"]["json_schema"].get("properties", {})
        and "missing" in c["output_contract"]["json_schema"].get("properties", {})
    ]
    assert len(input_contracts) == 60
    assert len(output_contracts) == 60

    applied = spec["contracts_applied"]
    assert applied["stages"] == ["L1", "L2", "L3", "L4", "L5", "L6", "L7"]
    assert applied["columns_with_contract"] == 60
    assert applied["columns_without_contract"] == 0
    assert applied["whole_column_refs_remaining"] == 0
    assert spec["wiring_verification_audit"]["columns_with_input_contract"] == 60


def test_fresh_export_passes_claude_validate_waterfall_spec(
    fresh_export: tuple[dict[str, Any], Path],
) -> None:
    _, out_path = fresh_export
    proc = subprocess.run(
        [sys.executable, str(CLAUDE_VALIDATOR_PATH), str(out_path)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "27 passed, 0 failed" in proc.stdout


def test_fresh_export_passes_validate_contracts(
    fresh_export: tuple[dict[str, Any], Path],
) -> None:
    _, out_path = fresh_export
    proc = subprocess.run(
        [
            sys.executable,
            str(CONTRACTS_VALIDATOR_PATH),
            "--spec",
            str(out_path),
            "--contracts",
            str(CONTRACTS_DIR),
            "--brief",
            str(BRIEF_FIELDS_PATH),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "60 passed, 0 failed" in proc.stdout


# ---------------------------------------------------------------------------
# 2. build_contract_prompt, check_contract_inputs, validate_contract_output
# ---------------------------------------------------------------------------


def test_build_contract_prompt_reads_only_declared_reads_and_matches_harness(
    cols_by_id: dict[str, dict[str, Any]],
) -> None:
    l1_001 = cols_by_id["L1-001"]  # reads ONLY L1-000.main_keyword
    runner_state = {
        "fields": {
            "L1-000": {
                "status": "OK",
                "missing": [],
                "main_keyword": "stainless cookware care",
                "overall_site_description": "SECRET_SITE_DESC_NEVER_DUMP",
                "first_party_evidence": [{"type": "note", "statement": "SECRET_EVIDENCE", "source": "lab"}],
            },
            "L1-903": {"status": "OK", "missing": [], "value": "SECRET_L1_903_NEVER_DUMP"},
        },
        "research_brief": {"keyword": "SECRET_BRIEF_VAL", "competitors": [{"domain": "secret.example"}]},
        "initial_inputs": {"raw_brief": "SECRET_RAW_BRIEF"},
    }
    built = runtime.build_contract_prompt(l1_001, runner_state)
    assert built["used_refs"] == ["L1-000.main_keyword"]
    assert built["missing_required"] == []
    assert built["upstream_insufficient"] == []
    assert built["resolved_reads"] == {"L1-000.main_keyword": "stainless cookware care"}
    assert "stainless cookware care" in built["user"]
    assert "SECRET_" not in built["user"]
    assert "SECRET_" not in built["system"]

    # Cross-check against waterfall-contracts/harness/prompt.py
    l1_contract = next(
        c for c in json.loads((CONTRACTS_DIR / "L1.json").read_text(encoding="utf-8"))["columns"]
        if c["field_id"] == "L1-001"
    )
    flat_ctx = {
        "L1-000": runner_state["fields"]["L1-000"],
        "L1-903": runner_state["fields"]["L1-903"],
        "research_brief": runner_state["research_brief"],
        "user_input": runner_state["initial_inputs"],
    }
    expected = harness_prompt.build(l1_contract, flat_ctx)
    assert built["user"] == expected["user"]
    assert built["missing_required"] == expected["missing_required"]
    assert built["used_refs"] == expected["used_refs"]
    assert built["upstream_insufficient"] == expected["upstream_insufficient"]
    assert built["system"].split("Output schema:")[0] == expected["system"].split("Output schema:")[0]


def test_build_contract_prompt_rejects_undeclared_tokens_and_system_tokens(
    cols_by_id: dict[str, dict[str, Any]],
) -> None:
    bad_col = json.loads(json.dumps(cols_by_id["L1-001"]))
    bad_col["dynamic_prompt"] = "Leak: {{row.L1-000.overall_site_description}}"
    with pytest.raises(ValueError, match="not listed in reads"):
        runtime.build_contract_prompt(bad_col, {"L1-000": {"overall_site_description": "x"}})

    bad_sys = json.loads(json.dumps(cols_by_id["L1-001"]))
    bad_sys["system_instruction"]["role"] = "Bad {{L1-000.main_keyword}}"
    with pytest.raises(ValueError, match="must not contain"):
        runtime.build_contract_prompt(bad_sys, {"L1-000": {"main_keyword": "x"}})


def test_check_contract_inputs_short_circuits_on_missing_required_and_upstream_insufficient(
    cols_by_id: dict[str, dict[str, Any]],
) -> None:
    l1_905 = cols_by_id["L1-905"]
    state_insufficient = {
        "fields": {
            "L1-903": {
                "status": "INSUFFICIENT_INPUT",
                "missing": ["L1-000.overall_site_description"],
                "value": "PLACEHOLDER_MUST_BE_BLOCKED",
            },
            "L1-901": {"status": "OK", "missing": [], "value": "informational_blog"},
            "L1-001": {"status": "OK", "missing": [], "value": "cast iron seasoning"},
            "L1-002": {"status": "OK", "missing": [], "value": "United States"},
            "L1-904": {"status": "OK", "missing": [], "primary_topic": "seasoning"},
        }
    }
    prompt_res = runtime.build_contract_prompt(l1_905, state_insufficient)
    assert "PLACEHOLDER_MUST_BE_BLOCKED" not in prompt_res["user"]
    assert "(not provided)" in prompt_res["user"]
    assert prompt_res["upstream_insufficient"] == ["L1-903"]
    assert prompt_res["missing_required"] == ["L1-903.value"]

    short = runtime.check_contract_inputs(l1_905, state_insufficient)
    assert short is not None
    assert short["status"] == "INSUFFICIENT_INPUT"
    assert short["missing"] == ["L1-903.value"]
    ok, errors = runtime.validate_contract_output(l1_905, short)
    assert ok, errors

    # Optional upstream INSUFFICIENT_INPUT does NOT short-circuit, still hides placeholder
    l4_905 = cols_by_id["L4-905"]
    state_opt_insuff = {
        "fields": {
            "L4-904": {"status": "INSUFFICIENT_INPUT", "missing": ["L1-000.first_party_evidence"], "value": "HIDDEN"},
            "L3-902": {"status": "OK", "missing": [], "items": [{"part_number": "05"}]},
            "L1-905": {"status": "OK", "missing": [], "adapted_prompt_framing": "Technical guide"},
        }
    }
    assert runtime.check_contract_inputs(l4_905, state_opt_insuff) is None
    built_opt = runtime.build_contract_prompt(l4_905, state_opt_insuff)
    assert "HIDDEN" not in built_opt["user"]
    assert "(not provided)" in built_opt["user"]


def test_all_60_columns_check_contract_inputs_validate_against_output_schema(
    fresh_export: tuple[dict[str, Any], Path],
) -> None:
    spec, _ = fresh_export
    for col in spec["columns"]:
        reads = col["input_contract"]["reads"]
        if not any(r.get("required") for r in reads):
            continue
        payload = runtime.check_contract_inputs(col, {})
        assert payload is not None, f"{col['field_id']} expected INSUFFICIENT_INPUT on empty state"
        assert payload["status"] == "INSUFFICIENT_INPUT"
        assert len(payload["missing"]) >= 1
        ok, errors = runtime.validate_contract_output(col, payload)
        assert ok, f"{col['field_id']} failed schema validation: {errors}"


def test_validate_contract_output_checks_schema_strictly(
    cols_by_id: dict[str, dict[str, Any]],
) -> None:
    l1_001 = cols_by_id["L1-001"]
    assert runtime.validate_contract_output(l1_001, {"status": "OK", "missing": [], "value": "cast iron"}) == (True, [])
    ok_bad_enum, errs1 = runtime.validate_contract_output(l1_001, {"status": "UNKNOWN", "missing": [], "value": "x"})
    assert not ok_bad_enum and errs1
    ok_extra, errs2 = runtime.validate_contract_output(l1_001, {"status": "OK", "missing": [], "value": "x", "extra": 1})
    assert not ok_extra and errs2
    ok_missing, errs3 = runtime.validate_contract_output(l1_001, {"status": "OK", "missing": []})
    assert not ok_missing and errs3


# ---------------------------------------------------------------------------
# 3. Code-enforced deterministic gates (L6-502, L4-909, L1-000)
# ---------------------------------------------------------------------------


def test_enforce_l6_502_no_publish_never_sets_ready_or_published_and_leaves_human_review_untouched(
    cols_by_id: dict[str, dict[str, Any]],
) -> None:
    l6_502 = cols_by_id["L6-502"]
    hr_empty = {"required": True, "approved_by": "", "approved_at": "", "notes": ""}
    base = {
        "status": "OK",
        "missing": [],
        "summary": "Manifest",
        "items": [{"artifact": "L4-301.value", "source_ref": "L4-301.value", "readiness": "READY"}],
        "canonical_url": "",
        "content_type": "",
        "meta_title": "Title",
        "meta_description": "Desc",
        "ssr_token_coverage": 0.98,
        "execution_tool": "deterministic_code",
        "confidence": None,
        "open_graph": {
            "og_title": "Title",
            "og_description": "Desc",
            "og_type": "",
            "og_url": "",
            "og_image_ref": "hero-1",
            "twitter_card": "summary_large_image",
        },
        "publish_status": "PUBLISHED",
        "human_review": hr_empty,
        "blocking_reasons": [],
    }

    for disallowed in ("READY", "READY_TO_PUBLISH", "PUBLISHED", "APPROVED", "APPROVED_FOR_PUBLISH", "LIVE"):
        inp = dict(base, publish_status=disallowed)
        out = runtime.enforce_l6_502_no_publish(inp)
        assert out["publish_status"] == "AWAITING_HUMAN_REVIEW"
        assert out["human_review"] == hr_empty
        ok, errs = runtime.validate_contract_output(l6_502, out)
        assert ok, errs

    # Pre-filled human_review must remain untouched
    custom_hr = {"required": True, "approved_by": "editor@site.example", "approved_at": "2026-12-28T12:00:00Z", "notes": "ok"}
    inp_custom = dict(base, publish_status="PUBLISHED", human_review=custom_hr)
    out_custom = runtime.enforce_l6_502_no_publish(inp_custom)
    assert out_custom["publish_status"] == "AWAITING_HUMAN_REVIEW"
    assert out_custom["human_review"] == custom_hr

    # Blockers force BLOCKED
    out_blocked = runtime.enforce_l6_502_no_publish(
        dict(base, blocking_reasons=[{"source_ref": "L6-501", "reason": "unverified claim"}])
    )
    assert out_blocked["publish_status"] == "BLOCKED"
    ok_b, errs_b = runtime.validate_contract_output(l6_502, out_blocked)
    assert ok_b, errs_b


def test_compute_l4_909_rhythm_delegates_to_rhythm_py_and_validates(
    cols_by_id: dict[str, dict[str, Any]],
) -> None:
    l4_909 = cols_by_id["L4-909"]
    good_text = (
        "## Intro\n\n"
        "Short sentence. Here is a much longer analytical sentence that expands the point with concrete detail and varied structure. Medium sentence here.\n\n"
        "## Details\n\n"
        "Brief line. Another considerably longer sentence designed to ensure standard deviation across sentences exceeds four and a half words easily. Done.\n"
    )
    res = runtime.compute_l4_909_rhythm(good_text)
    assert res["status"] == "OK"
    assert res["passed"] is True
    assert res["single_sentence_section_ratio"] == 0.0
    assert res["sentence_len_std_words"] >= 4.5
    assert res["execution_tool"] == "deterministic_code"
    ok, errs = runtime.validate_contract_output(l4_909, res)
    assert ok, errs

    parts_with_slop = {
        "L4-901": "## A\n\nOnly one sentence.\n\n## B\n\nAlso one sentence.\n",
        "L4-904": {"status": "INSUFFICIENT_INPUT", "missing": ["L1-000.first_party_evidence"], "value": ""},
        "L4-905": "## C\n\nWe delve into the tapestry.\n",
    }
    res_parts = runtime.compute_l4_909_rhythm(parts_with_slop)
    assert res_parts["status"] == "OK"
    assert res_parts["passed"] is False
    by_ref = {it["part_ref"]: it for it in res_parts["items"]}
    assert "L4-904" not in by_ref
    assert by_ref["L4-905"]["banned_phrases_found"] == ["delve into", "tapestry"]
    ok2, errs2 = runtime.validate_contract_output(l4_909, res_parts)
    assert ok2, errs2

    res_empty = runtime.compute_l4_909_rhythm("")
    assert res_empty["status"] == "INSUFFICIENT_INPUT"
    assert res_empty["passed"] is False
    ok3, errs3 = runtime.validate_contract_output(l4_909, res_empty)
    assert ok3, errs3


def test_build_l1_000_passthrough_copies_fields_and_computes_sha256_in_code(
    tmp_path: Path,
    cols_by_id: dict[str, dict[str, Any]],
) -> None:
    brief_path = tmp_path / "research_brief.json"
    brief_bytes = b'{"keyword":"edge waf","missing_data":[]}'
    brief_path.write_bytes(brief_bytes)
    expected_sha = hashlib.sha256(brief_bytes).hexdigest()

    evidence = [{"type": "benchmark", "statement": "p99 latency 4.2ms", "source": "internal-2026"}]
    initial_inputs = {
        "raw_brief": "Site: edge security...",
        "first_party_evidence": evidence,
        "research_brief_path": str(brief_path),
        "research_brief_sha256": "",
        "site_url": "https://example.org",
    }
    pt = runtime.build_l1_000_passthrough(initial_inputs)
    assert pt == {
        "first_party_evidence": evidence,
        "research_brief_path": str(brief_path),
        "research_brief_sha256": expected_sha,
        "site_url": "https://example.org",
    }
    evidence[0]["statement"] = "MUTATED"
    assert pt["first_party_evidence"][0]["statement"] == "p99 latency 4.2ms"
    evidence[0]["statement"] = "p99 latency 4.2ms"

    # Overwriting hallucinated LLM output validates against L1-000 output_schema
    llm_out = {
        "status": "OK",
        "missing": [],
        "overall_site_description": "Edge security platform",
        "content_type_profile": "technical_deep_dive",
        "main_keyword": "edge waf",
        "topics": ["waf", "latency"],
        "target_outcome": "demo request",
        "market": "Global",
        "first_party_evidence": [],
        "research_brief_path": "/hallucinated/brief.json",
        "research_brief_sha256": "0000",
        "site_url": "https://wrong.example",
    }
    merged = runtime.build_l1_000_passthrough(initial_inputs, base_payload=llm_out)
    assert merged["research_brief_path"] == str(brief_path)
    assert merged["research_brief_sha256"] == expected_sha
    assert merged["site_url"] == "https://example.org"
    assert merged["first_party_evidence"][0]["statement"] == "p99 latency 4.2ms"
    ok, errs = runtime.validate_contract_output(cols_by_id["L1-000"], merged)
    assert ok, errs


def test_zero_and_false_from_ok_upstream_are_not_treated_as_empty(
    cols_by_id: dict[str, dict[str, Any]],
) -> None:
    l6_502 = cols_by_id["L6-502"]
    state = {
        "fields": {
            "L4-301": {"status": "OK", "missing": [], "value": "Meta Title"},
            "L4-302": {"status": "OK", "missing": [], "value": "Meta Description"},
            "L4-303": {"status": "OK", "missing": [], "value": "meta-slug"},
            "L4-901": {"status": "OK", "missing": [], "value": "Part 1"},
            "L4-906": {"status": "OK", "missing": [], "value": "Part 6"},
            "L4-907": {"status": "OK", "missing": [], "items": [{"question": "Q", "answer": "A"}]},
            "L4-910": {"status": "OK", "missing": [], "json_ld": {"@context": "https://schema.org", "@graph": []}},
            "L5-902": {"status": "OK", "missing": [], "items": [{"asset_id": "hero-1"}]},
            "L6-501": {"status": "OK", "missing": [], "items": []},
            "L6-901": {"status": "OK", "missing": [], "items": [], "ssr_token_coverage": 0.0},
        }
    }
    assert runtime.check_contract_inputs(l6_502, state) is None
    built = runtime.build_contract_prompt(l6_502, state)
    assert "L6-901.ssr_token_coverage" in built["used_refs"]
    assert built["resolved_reads"]["L6-901.ssr_token_coverage"] == 0.0

