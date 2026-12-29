"""Tests for 60-column contract export merge, runtime contract enforcement, and deterministic gates."""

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
CLAUDE_VALIDATOR_PATH = REPO_ROOT / "scripts" / "claude_validate_waterfall_spec.py"
CONTRACTS_VALIDATOR_PATH = REPO_ROOT / "waterfall-contracts" / "scripts" / "validate_contracts.py"
ROOT_V48_SPEC_PATH = REPO_ROOT / "full_enterprise_waterfall_v4_8_audit_clean.json"


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


exporter = _load_module("export_full_v3_spec_json_test", SCRIPTS_DIR / "export_full_v3_spec_json.py")
enforcer = _load_module("contract_enforcer_test", SCRIPTS_DIR / "contract_enforcer.py")


@pytest.fixture(scope="module")
def exported_spec_and_path(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], Path]:
    out_path = tmp_path_factory.mktemp("spec_export") / "fresh_export.json"
    rc = exporter.main(["--output", str(out_path)])
    assert rc == 0
    data = json.loads(out_path.read_text(encoding="utf-8"))
    return data, out_path


@pytest.fixture(scope="module")
def columns_by_id(exported_spec_and_path: tuple[dict[str, Any], Path]) -> dict[str, dict[str, Any]]:
    spec, _ = exported_spec_and_path
    return {col["field_id"]: col for col in spec["columns"]}


# ---------------------------------------------------------------------------
# 1. Task 1 & W10: Export embeds all 60 contracts and passes both validators
# ---------------------------------------------------------------------------


def test_fresh_export_embeds_all_60_contracts_without_touching_v48_root(
    exported_spec_and_path: tuple[dict[str, Any], Path],
) -> None:
    spec, out_path = exported_spec_and_path
    assert out_path.is_file()
    cols = spec["columns"]
    assert len(cols) == 60

    with_input_contract = [
        c for c in cols if isinstance(c.get("input_contract"), dict) and isinstance(c["input_contract"].get("reads"), list)
    ]
    assert len(with_input_contract) == 60

    for col in cols:
        oc = col["output_contract"]
        assert oc["output_type"] == "json"
        js = oc["json_schema"]
        assert isinstance(js, dict)
        assert "status" in js.get("properties", {})
        assert "missing" in js.get("properties", {})

    applied = spec["contracts_applied"]
    assert applied["columns_with_contract"] == 60
    assert applied["columns_without_contract"] == 0
    assert applied["whole_column_refs_remaining"] == 0
    assert spec["wiring_verification_audit"]["columns_with_input_contract"] == 60


def test_fresh_export_passes_claude_validator(
    exported_spec_and_path: tuple[dict[str, Any], Path],
) -> None:
    _, out_path = exported_spec_and_path
    proc = subprocess.run(
        [sys.executable, str(CLAUDE_VALIDATOR_PATH), str(out_path)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "27 passed, 0 failed" in proc.stdout


def test_fresh_export_passes_contracts_validator(
    exported_spec_and_path: tuple[dict[str, Any], Path],
) -> None:
    _, out_path = exported_spec_and_path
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
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "60 passed, 0 failed" in proc.stdout


# ---------------------------------------------------------------------------
# 2. Task 2: Input isolation, INSUFFICIENT_INPUT short-circuit, output schema
# ---------------------------------------------------------------------------


def test_prompt_inputs_restrict_strictly_to_reads_and_prevent_leaks(
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    l1_001 = columns_by_id["L1-001"]  # reads ONLY L1-000.main_keyword
    state_values = {
        "L1-000": {
            "status": "OK",
            "missing": [],
            "main_keyword": "cloud edge waf",
            "overall_site_description": "SECRET_UNREAD_SITE_DESCRIPTION",
            "first_party_evidence": [{"type": "metric", "statement": "SECRET_EVIDENCE", "source": "internal"}],
        },
        "L1-903": {"status": "OK", "missing": [], "value": "SECRET_L1_903_OUTPUT"},
    }
    research_brief = {"keyword": "SECRET_BRIEF_KEYWORD", "competitors": [{"domain": "secret-rival.example"}]}
    initial_inputs = {"raw_brief": "SECRET_RAW_BRIEF", "site_url": "https://secret-site.example"}

    inputs_dict, missing, upstream_insuff = enforcer.build_contract_prompt_inputs(
        l1_001, state_values, research_brief, initial_inputs
    )
    assert inputs_dict == {"L1-000.main_keyword": "cloud edge waf"}
    assert missing == []
    assert upstream_insuff == []

    serialized = json.dumps(inputs_dict)
    assert "SECRET_UNREAD_SITE_DESCRIPTION" not in serialized
    assert "SECRET_EVIDENCE" not in serialized
    assert "SECRET_L1_903_OUTPUT" not in serialized
    assert "SECRET_BRIEF_KEYWORD" not in serialized
    assert "SECRET_RAW_BRIEF" not in serialized

    built = enforcer.build_contract_prompt_messages(l1_001, state_values, research_brief, initial_inputs)
    assert "cloud edge waf" in built["user"]
    assert "SECRET_" not in built["user"]


def test_ok_upstream_false_and_zero_are_not_treated_as_empty(
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    l6_502 = columns_by_id["L6-502"]
    state_values = {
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
    inputs_dict, missing, upstream_insuff = enforcer.build_contract_prompt_inputs(l6_502, state_values)
    assert missing == []
    assert upstream_insuff == []
    assert inputs_dict["L6-901.ssr_token_coverage"] == 0.0


def test_short_circuit_on_missing_required_read_without_llm(
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    l4_904 = columns_by_id["L4-904"]  # requires L1-000.first_party_evidence
    state_values = {
        "L1-000": {"status": "OK", "missing": [], "first_party_evidence": []},
        "L3-902": {"status": "OK", "missing": [], "items": [{"part_number": "04"}]},
        "L1-905": {"status": "OK", "missing": [], "adapted_prompt_framing": "Technical B2B"},
    }
    llm_called = False

    def _never_call_llm() -> None:
        nonlocal llm_called
        llm_called = True

    short = enforcer.should_short_circuit_insufficient_input(l4_904, state_values)
    if short is None:
        _never_call_llm()

    assert not llm_called
    assert short is not None
    assert short["status"] == "INSUFFICIENT_INPUT"
    assert short["missing"] == ["L1-000.first_party_evidence"]
    ok, errors = enforcer.validate_output_against_contract(l4_904, short)
    assert ok, errors


def test_short_circuit_on_upstream_insufficient_input_blocks_placeholders(
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    l1_905 = columns_by_id["L1-905"]  # requires L1-903.value, L1-901.value, L1-001.value, L1-002.value, L1-904.primary_topic
    state_values = {
        "L1-903": {"status": "INSUFFICIENT_INPUT", "missing": ["L1-000.overall_site_description"], "value": "stale placeholder"},
        "L1-901": {"status": "OK", "missing": [], "value": "informational_blog"},
        "L1-001": {"status": "OK", "missing": [], "value": "cast iron care"},
        "L1-002": {"status": "OK", "missing": [], "value": "United States"},
        "L1-904": {"status": "OK", "missing": [], "primary_topic": "cleaning"},
    }
    inputs_dict, missing, upstream_insuff = enforcer.build_contract_prompt_inputs(l1_905, state_values)
    assert "L1-903.value" not in inputs_dict
    assert missing == ["L1-903.value"]
    assert upstream_insuff == ["L1-903"]

    short = enforcer.should_short_circuit_insufficient_input(l1_905, state_values)
    assert short is not None
    assert short["status"] == "INSUFFICIENT_INPUT"
    assert short["missing"] == ["L1-903.value"]
    ok, errors = enforcer.validate_output_against_contract(l1_905, short)
    assert ok, errors


def test_optional_upstream_insufficient_input_does_not_short_circuit_and_hides_placeholder(
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    l4_905 = columns_by_id["L4-905"]  # L4-904.value is optional; L3-902.items & L1-905.adapted_prompt_framing required
    state_values = {
        "L4-904": {"status": "INSUFFICIENT_INPUT", "missing": ["L1-000.first_party_evidence"], "value": "DO_NOT_LEAK"},
        "L3-902": {"status": "OK", "missing": [], "items": [{"part_number": "05"}]},
        "L1-905": {"status": "OK", "missing": [], "adapted_prompt_framing": "Practical kitchen care"},
    }
    inputs_dict, missing, upstream_insuff = enforcer.build_contract_prompt_inputs(l4_905, state_values)
    assert missing == []
    assert upstream_insuff == ["L4-904"]
    assert "L4-904.value" not in inputs_dict
    assert enforcer.should_short_circuit_insufficient_input(l4_905, state_values) is None

    built = enforcer.build_contract_prompt_messages(l4_905, state_values)
    assert "DO_NOT_LEAK" not in built["user"]
    assert "(not provided)" in built["user"]


def test_all_60_columns_short_circuit_validate_against_own_output_schema(
    exported_spec_and_path: tuple[dict[str, Any], Path],
) -> None:
    spec, _ = exported_spec_and_path
    for col in spec["columns"]:
        reads = col["input_contract"]["reads"]
        if not any(r.get("required") for r in reads):
            continue
        short = enforcer.should_short_circuit_insufficient_input(col, {}, {}, {})
        assert short is not None, f"{col['field_id']} expected short-circuit with empty state"
        assert short["status"] == "INSUFFICIENT_INPUT"
        assert len(short["missing"]) >= 1
        ok, errors = enforcer.validate_output_against_contract(col, short)
        assert ok, f"{col['field_id']} short-circuit failed schema validation: {errors}"


def test_validate_output_against_contract_rejects_bad_payloads(
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    l1_001 = columns_by_id["L1-001"]
    ok, errors = enforcer.validate_output_against_contract(
        l1_001, {"status": "OK", "missing": [], "value": "cast iron care"}
    )
    assert ok and errors == []

    # Bad enum
    ok_enum, errs_enum = enforcer.validate_output_against_contract(
        l1_001, {"status": "MAYBE", "missing": [], "value": "x"}
    )
    assert not ok_enum and errs_enum

    # Extra property rejected (additionalProperties: false)
    ok_extra, errs_extra = enforcer.validate_output_against_contract(
        l1_001, {"status": "OK", "missing": [], "value": "x", "extra_field": 123}
    )
    assert not ok_extra and errs_extra

    # Missing required property
    ok_missing, errs_missing = enforcer.validate_output_against_contract(
        l1_001, {"status": "OK", "missing": []}
    )
    assert not ok_missing and errs_missing


# ---------------------------------------------------------------------------
# 3. Task 3: Code-enforced gates (L6-502, L4-909, L1-000)
# ---------------------------------------------------------------------------


def test_enforce_l6_502_no_auto_publish_blocks_ready_and_published_and_wipes_spoofed_review(
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    l6_502 = columns_by_id["L6-502"]
    base_manifest = {
        "status": "OK",
        "missing": [],
        "summary": "Manifest assembled",
        "items": [{"artifact": "L4-301.value", "source_ref": "L4-301.value", "readiness": "READY"}],
        "canonical_url": "",
        "content_type": "",
        "meta_title": "Title",
        "meta_description": "Description",
        "ssr_token_coverage": 0.99,
        "execution_tool": "deterministic_assembly",
        "confidence": None,
        "open_graph": {
            "og_title": "Title",
            "og_description": "Description",
            "og_type": "",
            "og_url": "",
            "og_image_ref": "hero-1",
            "twitter_card": "summary_large_image",
        },
        "publish_status": "PUBLISHED",
        "human_review": {
            "required": False,
            "approved_by": "llm-auto",
            "approved_at": "2026-12-28T00:00:00Z",
            "notes": "self-approved",
        },
        "blocking_reasons": [],
    }
    for bad_status in ("PUBLISHED", "READY", "READY_TO_PUBLISH", "APPROVED_FOR_PUBLISH"):
        candidate = dict(base_manifest, publish_status=bad_status)
        enforced = enforcer.enforce_l6_502_no_auto_publish(candidate)
        assert enforced["publish_status"] == "AWAITING_HUMAN_REVIEW"
        assert enforced["human_review"] == {
            "required": True,
            "approved_by": "",
            "approved_at": "",
            "notes": "",
        }
        ok, errors = enforcer.validate_output_against_contract(l6_502, enforced)
        assert ok, errors

    # With blocking reasons -> BLOCKED
    blocked = enforcer.enforce_l6_502_no_auto_publish(
        dict(base_manifest, blocking_reasons=[{"source_ref": "L6-501", "reason": "unverified claim"}])
    )
    assert blocked["publish_status"] == "BLOCKED"
    ok_b, errs_b = enforcer.validate_output_against_contract(l6_502, blocked)
    assert ok_b, errs_b


def test_compute_l4_909_rhythm_delegates_to_rhythm_module_and_matches_schema(
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    l4_909 = columns_by_id["L4-909"]

    varied_draft = (
        "## One\n\n"
        "Short one. This sentence is quite a lot longer than the first one was, by design. Mid length here.\n\n"
        "## Two\n\n"
        "Tiny. Another sentence that runs on for a good while so that lengths differ widely across the text. Ok then.\n"
    )
    res_ok = enforcer.compute_l4_909_rhythm(varied_draft)
    assert res_ok["status"] == "OK"
    assert res_ok["passed"] is True
    assert res_ok["single_sentence_section_ratio"] == 0.0
    assert res_ok["sentence_len_std_words"] >= 4.5
    assert res_ok["execution_tool"] == "deterministic_code"
    ok, errors = enforcer.validate_output_against_contract(l4_909, res_ok)
    assert ok, errors

    flat_parts = {
        "L4-901": "## A\n\nOne two three.\n\n## B\n\nFour five six.\n\n## C\n\nSeven eight nine.\n",
        "L4-904": {"status": "INSUFFICIENT_INPUT", "missing": ["L1-000.first_party_evidence"], "value": ""},
        "L4-905": "## D\n\nWe delve into the tapestry.\n",
    }
    res_flat = enforcer.compute_l4_909_rhythm(flat_parts)
    assert res_flat["status"] == "OK"
    assert res_flat["passed"] is False
    assert res_flat["single_sentence_section_ratio"] == 1.0
    by_part = {it["part_ref"]: it for it in res_flat["items"]}
    assert "L4-904" not in by_part
    assert by_part["L4-905"]["banned_phrases_found"] == ["delve into", "tapestry"]
    ok_flat, errs_flat = enforcer.validate_output_against_contract(l4_909, res_flat)
    assert ok_flat, errs_flat

    res_empty = enforcer.compute_l4_909_rhythm("")
    assert res_empty["status"] == "INSUFFICIENT_INPUT"
    assert res_empty["passed"] is False
    ok_empty, errs_empty = enforcer.validate_output_against_contract(l4_909, res_empty)
    assert ok_empty, errs_empty


def test_populate_l1_000_provenance_copies_fields_and_computes_sha256_in_code(
    tmp_path: Path,
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    brief_file = tmp_path / "brief.json"
    brief_bytes = b'{"keyword":"cast iron care"}'
    brief_file.write_bytes(brief_bytes)
    expected_sha = hashlib.sha256(brief_bytes).hexdigest()

    evidence = [{"type": "measurement", "statement": "Tested 12 pans", "source": "lab-log-2026"}]
    initial_inputs = {
        "raw_brief": "Site: cookware guide...",
        "first_party_evidence": evidence,
        "research_brief_path": str(brief_file),
        "research_brief_sha256": "",
        "site_url": "https://cookware.example.com",
    }
    prov = enforcer.populate_l1_000_provenance(initial_inputs)
    assert prov == {
        "first_party_evidence": evidence,
        "research_brief_path": str(brief_file),
        "research_brief_sha256": expected_sha,
        "site_url": "https://cookware.example.com",
    }

    # Overwrites LLM-hallucinated values when merging into an L1-000 payload
    llm_payload = {
        "status": "OK",
        "missing": [],
        "overall_site_description": "Cookware guide",
        "content_type_profile": "informational_blog",
        "main_keyword": "cast iron care",
        "topics": ["cleaning", "oiling"],
        "target_outcome": "newsletter signup",
        "market": "US",
        "first_party_evidence": [{"type": "fake", "statement": "LLM invented", "source": "fake"}],
        "research_brief_path": "/wrong/path.json",
        "research_brief_sha256": "deadbeef",
        "site_url": "https://hallucinated.example",
    }
    merged = enforcer.populate_l1_000_provenance(initial_inputs, base_payload=llm_payload)
    assert merged["research_brief_sha256"] == expected_sha
    assert merged["site_url"] == "https://cookware.example.com"
    assert merged["first_party_evidence"][0]["statement"] == "Tested 12 pans"

    # Deep copy guarantees caller mutation doesn't corrupt returned provenance
    evidence[0]["statement"] = "mutated"
    assert prov["first_party_evidence"][0]["statement"] == "Tested 12 pans"
    assert merged["first_party_evidence"][0]["statement"] == "Tested 12 pans"

    ok, errors = enforcer.validate_output_against_contract(columns_by_id["L1-000"], merged)
    assert ok, errors


def test_canonical_two_arg_state_and_api_aliases(
    tmp_path: Path,
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    brief_file = tmp_path / "brief_two_arg.json"
    brief_bytes = b'{"keyword":"edge waf","serp_top10":[{"url":"https://a.example"}]}'
    brief_file.write_bytes(brief_bytes)
    expected_sha = hashlib.sha256(brief_bytes).hexdigest()

    state = {
        "fields": {
            "L1-000": {"status": "OK", "missing": [], "main_keyword": "edge waf"},
            "L1-901": {"status": "OK", "missing": [], "value": "technical_deep_dive"},
            "L1-001": {"status": "OK", "missing": [], "value": "edge waf"},
            "L1-002": {"status": "OK", "missing": [], "value": "UK"},
            "L1-903": {"status": "INSUFFICIENT_INPUT", "missing": ["L1-000.overall_site_description"], "value": "stale"},
            "L1-904": {"status": "OK", "missing": [], "primary_topic": "waf architecture"},
        },
        "initial_inputs": {
            "raw_brief": "Technical WAF guide",
            "first_party_evidence": [{"type": "benchmark", "statement": "1.2ms p99", "source": "bench-2026"}],
            "research_brief_path": str(brief_file),
            "site_url": "https://waf.example.co.uk",
        },
        "_resolved_research_brief": {"serp_top10": [{"url": "https://a.example"}]},
    }

    # 2-arg build_contract_prompt_inputs on L1-001 reads ONLY L1-000.main_keyword
    allowed, missing, upstream_insuff = enforcer.build_contract_prompt_inputs(columns_by_id["L1-001"], state)
    assert allowed == {"L1-000.main_keyword": "edge waf"}
    assert missing == []
    assert upstream_insuff == []

    # 2-arg should_short_circuit_insufficient catches upstream INSUFFICIENT_INPUT in state["fields"]
    short = enforcer.should_short_circuit_insufficient(columns_by_id["L1-905"], state)
    assert short is not None
    assert short["status"] == "INSUFFICIENT_INPUT"
    assert short["missing"] == ["L1-903.value"]

    # validate_column_output validates both short-circuit and L6-502 enforcement
    ok_short, errs_short = enforcer.validate_column_output(columns_by_id["L1-905"], short)
    assert ok_short, errs_short

    l6_enforced = enforcer.enforce_l6_502_no_self_publish(
        {
            "status": "OK",
            "missing": [],
            "summary": "Ready check",
            "items": [],
            "canonical_url": "",
            "content_type": "",
            "meta_title": "T",
            "meta_description": "D",
            "ssr_token_coverage": 1.0,
            "execution_tool": "deterministic_assembly",
            "confidence": None,
            "open_graph": {
                "og_title": "T",
                "og_description": "D",
                "og_type": "article",
                "og_url": "",
                "og_image_ref": "img-1",
                "twitter_card": "summary",
            },
            "publish_status": "READY",
            "human_review": {"required": False, "approved_by": "bot", "approved_at": "now", "notes": "auto"},
            "blocking_reasons": [],
        }
    )
    assert l6_enforced["publish_status"] == "AWAITING_HUMAN_REVIEW"
    assert l6_enforced["human_review"]["required"] is True
    assert l6_enforced["human_review"]["approved_by"] == ""
    ok_l6, errs_l6 = enforcer.validate_column_output(columns_by_id["L6-502"], l6_enforced)
    assert ok_l6, errs_l6

    # build_l1_000_provenance accepts pipeline state or initial_inputs
    prov = enforcer.build_l1_000_provenance(state)
    assert prov["research_brief_sha256"] == expected_sha
    assert prov["site_url"] == "https://waf.example.co.uk"
    assert prov["first_party_evidence"] == [{"type": "benchmark", "statement": "1.2ms p99", "source": "bench-2026"}]


def test_exporter_with_contracts_flag_default_true_and_no_with_contracts(tmp_path: Path) -> None:
    default_out = tmp_path / "with_contracts.json"
    rc_default = exporter.main(["--output", str(default_out)])
    assert rc_default == 0
    with_spec = json.loads(default_out.read_text(encoding="utf-8"))
    assert len(with_spec["columns"]) == 60
    assert all("input_contract" in c for c in with_spec["columns"])
    assert with_spec["contracts_applied"]["columns_with_contract"] == 60

    no_contracts_out = tmp_path / "without_contracts.json"
    rc_without = exporter.main(["--output", str(no_contracts_out), "--no-with-contracts"])
    assert rc_without == 0
    without_spec = json.loads(no_contracts_out.read_text(encoding="utf-8"))
    assert len(without_spec["columns"]) == 60
    assert "contracts_applied" not in without_spec
    assert all("input_contract" not in c for c in without_spec["columns"])


def test_wave2_contract_enforcer_api_end_to_end(
    columns_by_id: dict[str, dict[str, Any]],
) -> None:
    loaded = enforcer.load_column_contracts()
    assert len(loaded) == 60
    assert "L1-000" in loaded and "L6-502" in loaded

    # check_contract_inputs: OK path restricts filtered_reads strictly to input_contract.reads
    l1_001_spec = columns_by_id["L1-001"]
    state_ok = {
        "L1-000": {
            "status": "OK",
            "missing": [],
            "main_keyword": "zero trust edge",
            "overall_site_description": "LEAKED_SECRET_DESC",
        },
        "L1-903": {"status": "OK", "missing": [], "value": "LEAKED_L1_903"},
    }
    ok, filtered, insuff = enforcer.check_contract_inputs("L1-001", state_ok, {}, l1_001_spec)
    assert ok is True
    assert insuff is None
    assert filtered == {"L1-000.main_keyword": "zero trust edge"}

    # build_contract_prompt_context strips any unlisted keys even if caller passes extra entries
    dirty_reads = dict(filtered)
    dirty_reads["L1-000.overall_site_description"] = "LEAKED_SECRET_DESC"
    dirty_reads["L1-903"] = {"value": "LEAKED_L1_903"}
    ctx = enforcer.build_contract_prompt_context("L1-001", dirty_reads, l1_001_spec)
    assert ctx["column_id"] == "L1-001"
    assert ctx["reads"] == {"L1-000.main_keyword": "zero trust edge"}
    assert "LEAKED_" not in ctx["user"]
    assert "zero trust edge" in ctx["user"]

    # validate_contract_output accepts valid output and rejects bad output
    valid_ok, valid_errs = enforcer.validate_contract_output(
        "L1-001", {"status": "OK", "missing": [], "value": "zero trust edge"}, l1_001_spec
    )
    assert valid_ok and valid_errs == []
    bad_ok, bad_errs = enforcer.validate_contract_output(
        "L1-001", {"status": "OK", "missing": [], "value": "zero trust edge", "extra": 1}, l1_001_spec
    )
    assert not bad_ok and bad_errs

    # check_contract_inputs stops on upstream INSUFFICIENT_DATA as well as INSUFFICIENT_INPUT
    state_insuff_data = {
        "L1-903": {"status": "INSUFFICIENT_DATA", "missing": ["L1-000.overall_site_description"], "value": "stale"},
        "L1-901": {"status": "OK", "missing": [], "value": "informational_blog"},
        "L1-001": {"status": "OK", "missing": [], "value": "zero trust edge"},
        "L1-002": {"status": "OK", "missing": [], "value": "UK"},
        "L1-904": {"status": "OK", "missing": [], "primary_topic": "edge security"},
    }
    ok_data, _, insuff_data = enforcer.check_contract_inputs(
        "L1-905", state_insuff_data, {}, columns_by_id["L1-905"]
    )
    assert ok_data is False
    assert insuff_data is not None
    assert insuff_data["status"] == "INSUFFICIENT_INPUT"
    assert insuff_data["missing"] == ["L1-903.value"]
    ok_schema, errs_schema = enforcer.validate_contract_output("L1-905", insuff_data, columns_by_id["L1-905"])
    assert ok_schema, errs_schema

    # compute_l4_909_rhythm normalizes `.value` keys from filtered_reads to L4-90x part_ref enum
    rhythm_res = enforcer.compute_l4_909_rhythm(
        {
            "L4-901.value": "## Intro\n\nShort. A much longer explanation sentence with plenty of extra words to vary rhythm. Medium sentence.\n",
            "L4-904.value": {"status": "INSUFFICIENT_DATA", "value": "ignored"},
        }
    )
    assert rhythm_res["status"] == "OK"
    assert rhythm_res["items"][0]["part_ref"] == "L4-901"
    ok_rhythm, errs_rhythm = enforcer.validate_contract_output("L4-909", rhythm_res, columns_by_id["L4-909"])
    assert ok_rhythm, errs_rhythm
