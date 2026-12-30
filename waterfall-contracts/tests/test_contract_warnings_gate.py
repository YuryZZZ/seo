"""Tests for TASK-158: W4/W5 false-positive refinements and --fail-on CLI gate in scripts/contract_report.py.

Run from waterfall-contracts/:
    python -m unittest tests.test_contract_warnings_gate -v
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

WORKSPACE = Path(__file__).resolve().parent.parent
REPO_ROOT = WORKSPACE.parent
CONTRACTS_DIR = WORKSPACE / "contracts"
BRIEF_PATH = WORKSPACE / "spec" / "BRIEF_FIELDS.md"
SPEC_CANDIDATES = (
    REPO_ROOT
    / "waterfall-content-os"
    / "waterfall-content-os"
    / "data"
    / "imports"
    / "enterprise_v2"
    / "full_v3_clean_60col_production_spec.json",
    REPO_ROOT / "full_enterprise_waterfall_v4_8_audit_clean.json",
    WORKSPACE / "spec" / "spec.json",
)
SPEC_PATH = next((p for p in SPEC_CANDIDATES if p.is_file()), SPEC_CANDIDATES[0])

_cr_spec = importlib.util.spec_from_file_location(
    "contract_report_task158", WORKSPACE / "scripts" / "contract_report.py"
)
assert _cr_spec is not None and _cr_spec.loader is not None
cr = importlib.util.module_from_spec(_cr_spec)
_cr_spec.loader.exec_module(cr)


def _spec_col(fid: str, level: int) -> dict:
    return {
        "field_id": fid,
        "field_name": fid.lower(),
        "waterfall_level": level,
        "dynamic_prompt": "",
        "system_instruction": {"rules": []},
    }


def _contract(fid: str, reads=(), props=None, required=None, rules=()) -> dict:
    props = props if props is not None else {"value": {"type": "string"}}
    base = {
        "status": {"type": "string", "enum": ["OK", "INSUFFICIENT_INPUT"]},
        "missing": {"type": "array", "items": {"type": "string"}},
    }
    base.update(props)
    req = required if required is not None else ["status", "missing"] + list(props)
    return {
        "field_id": fid,
        "field_name": fid.lower(),
        "reads": [{"ref": r, "required": True, "why": "x"} for r in reads],
        "output_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": req,
            "properties": base,
        },
        "system_instruction": {"role": "r", "rules": list(rules), "output_rule": "o"},
        "dynamic_prompt": "",
    }


def _run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cr.main(argv)
    return code, out.getvalue(), err.getvalue()


class FalsePositiveRefinementTests(unittest.TestCase):
    def test_schema_org_json_ld_not_flagged_for_w4_or_w5(self) -> None:
        json_ld_schema = {
            "type": "object",
            "additionalProperties": False,
            "required": ["@context", "@graph"],
            "properties": {
                "@context": {"type": "string", "enum": ["https://schema.org"]},
                "@graph": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["@type", "@id"],
                        "properties": {
                            "@type": {"type": "string"},
                            "@id": {"type": "string"},
                            "citation": {"type": "array", "items": {"type": "string"}},
                            "itemListElement": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "additionalProperties": False,
                                    "required": ["@type", "position", "name", "item"],
                                    "properties": {
                                        "@type": {"type": "string", "enum": ["ListItem"]},
                                        "position": {"type": "integer", "minimum": 1},
                                        "name": {"type": "string"},
                                        "item": {"type": "string"},
                                    },
                                },
                            },
                        },
                    },
                },
            },
        }
        c_clean = _contract("L4-910", props={"json_ld": json_ld_schema})
        report = cr.build_report([_spec_col("L4-910", 4)], {"L4": [c_clean]}, set())
        self.assertEqual(report["warning_counts"]["W4"], 0)
        self.assertEqual(report["warning_counts"]["W5"], 0)

        # A non-json_ld object array without source_ref on the same contract still triggers W5.
        c_with_ungrounded = _contract(
            "L4-910",
            props={
                "json_ld": json_ld_schema,
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["claim"],
                        "properties": {"claim": {"type": "string"}},
                    },
                },
            },
        )
        report2 = cr.build_report([_spec_col("L4-910", 4)], {"L4": [c_with_ungrounded]}, set())
        w5_msgs = [w["message"] for w in report2["warnings"] if w["code"] == "W5"]
        self.assertEqual(len(w5_msgs), 1)
        self.assertIn("array items", w5_msgs[0])

    def test_first_party_evidence_passthrough_with_source_not_flagged_w5(self) -> None:
        passthrough = _contract(
            "L1-000",
            props={
                "first_party_evidence": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "statement", "source"],
                        "properties": {
                            "type": {"type": "string"},
                            "statement": {"type": "string"},
                            "source": {"type": "string"},
                        },
                    },
                }
            },
        )
        report = cr.build_report([_spec_col("L1-000", 1)], {"L1": [passthrough]}, set())
        self.assertEqual(report["warning_counts"]["W5"], 0)

        # Without `source` (and without `source_ref`), W5 still fires.
        ungrounded = _contract(
            "L1-000",
            props={
                "first_party_evidence": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["statement"],
                        "properties": {"statement": {"type": "string"}},
                    },
                }
            },
        )
        report2 = cr.build_report([_spec_col("L1-000", 1)], {"L1": [ungrounded]}, set())
        self.assertEqual(report2["warning_counts"]["W5"], 1)

    def test_nested_string_array_inside_source_ref_item_not_flagged_w4(self) -> None:
        grounded_outline = _contract(
            "L3-901",
            props={
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["heading", "proof_candidates", "source_ref"],
                        "properties": {
                            "heading": {"type": "string"},
                            "proof_candidates": {"type": "array", "items": {"type": "string"}},
                            "source_ref": {"type": "string"},
                        },
                    },
                }
            },
        )
        report = cr.build_report([_spec_col("L3-901", 3)], {"L3": [grounded_outline]}, set())
        self.assertEqual(report["warning_counts"]["W4"], 0)
        self.assertEqual(report["warning_counts"]["W5"], 0)

        # Top-level fact-like string arrays without enclosing source_ref still trigger W4.
        top_level_gaps = _contract(
            "L2-102",
            props={
                "competitor_gaps": {"type": "array", "items": {"type": "string"}},
                "proof_opportunities": {"type": "array", "items": {"type": "string"}},
            },
        )
        report2 = cr.build_report([_spec_col("L2-102", 2)], {"L2": [top_level_gaps]}, set())
        self.assertEqual(report2["warning_counts"]["W4"], 2)

    @unittest.skipUnless(CONTRACTS_DIR.is_dir(), "real contracts directory not present")
    def test_real_contracts_suppress_structural_false_positives_and_keep_genuine_warnings(self) -> None:
        code, out, err = _run_cli(["--contracts", str(CONTRACTS_DIR), "--json"])
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        warnings = report["warnings"]

        self.assertFalse(
            any(w["field_id"] == "L4-910" and "json_ld" in w["message"] for w in warnings),
            "L4-910 json_ld paths should not trigger W4/W5",
        )
        self.assertFalse(
            any(w["field_id"] == "L1-000" and "first_party_evidence" in w["message"] for w in warnings),
            "L1-000 first_party_evidence pass-through should not trigger W5",
        )
        self.assertFalse(
            any(w["field_id"] == "L3-901" and "proof_candidates" in w["message"] for w in warnings),
            "L3-901 items[].proof_candidates inside grounded item should not trigger W4",
        )
        # Genuine warnings remain visible.
        self.assertEqual(report["warning_counts"]["W1"], 0)
        self.assertEqual(report["warning_counts"]["W2"], 0)
        self.assertEqual(report["warning_counts"]["W6"], 0)
        self.assertGreater(report["warning_counts"]["W4"], 0)
        self.assertGreater(report["warning_counts"]["W5"], 0)


class GenuineWarningDetectionTests(unittest.TestCase):
    def test_genuine_w1_w2_w5_w6_still_detected(self) -> None:
        c = _contract(
            "L2-101",
            reads=["research_brief.country"],
            props={
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["claim"],
                        "properties": {"claim": {"type": "string"}},
                    },
                },
                "score": {"type": "integer"},
            },
            rules=["Cross-check against L1-001.value before scoring."],
        )
        report = cr.build_report(
            [_spec_col("L2-101", 2)],
            {"L2": [c]},
            cr.nullable_brief_paths_from_text(""),
        )
        self.assertEqual(report["warning_counts"]["W1"], 1)
        self.assertEqual(report["warning_counts"]["W2"], 1)
        self.assertEqual(report["warning_counts"]["W5"], 1)
        self.assertEqual(report["warning_counts"]["W6"], 1)


class FailOnGateCliTests(unittest.TestCase):
    def test_parse_fail_on_case_insensitive_whitespace_tolerant_and_validation(self) -> None:
        self.assertEqual(cr.parse_fail_on(None), [])
        self.assertEqual(cr.parse_fail_on(" w2 , w6 , W2 "), ["W2", "W6"])
        self.assertEqual(cr.parse_fail_on(["w1", " w5 , W6 "]), ["W1", "W5", "W6"])
        for bad in ("", "   ", ",", "W9", "W2,BOGUS"):
            with self.assertRaises(cr.ReportInputError, msg=f"raw={bad!r}"):
                cr.parse_fail_on(bad)

    @unittest.skipUnless(CONTRACTS_DIR.is_dir(), "real contracts directory not present")
    def test_fail_on_w2_w6_exits_0_on_current_contracts(self) -> None:
        code, out, err = _run_cli(
            ["--contracts", str(CONTRACTS_DIR), "--fail-on", "W2,W6", "--json"]
        )
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["coverage"]["overall"]["in_spec"], 60)
        self.assertEqual(report["coverage"]["overall"]["with_contract"], 60)
        self.assertEqual(report["warning_counts"]["W2"], 0)
        self.assertEqual(report["warning_counts"]["W6"], 0)

        if SPEC_PATH.is_file():
            argv = [
                "--spec",
                str(SPEC_PATH),
                "--contracts",
                str(CONTRACTS_DIR),
                "--fail-on",
                " w2 , w6 ",
                "--json",
            ]
            if BRIEF_PATH.is_file():
                argv += ["--brief", str(BRIEF_PATH)]
            code2, out2, err2 = _run_cli(argv)
            self.assertEqual(code2, 0, err2)
            self.assertEqual(json.loads(out2)["warning_counts"]["W2"], 0)

    def test_fail_on_exits_1_when_requested_warning_present_and_default_exits_0(self) -> None:
        noisy = _contract(
            "L2-101",
            reads=["research_brief.country"],
            props={"score": {"type": "integer"}},
            rules=["Always validate with L1-001.value."],
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec_file = root / "spec.json"
            spec_file.write_text(json.dumps({"columns": [_spec_col("L2-101", 2)]}), encoding="utf-8")
            contracts_dir = root / "contracts"
            contracts_dir.mkdir()
            (contracts_dir / "L2.json").write_text(
                json.dumps({"stage": "L2", "columns": [noisy]}),
                encoding="utf-8",
            )

            # Default (no --fail-on) exits 0 even though W1, W2, W6 are present.
            code_default, out_default, err_default = _run_cli(
                ["--spec", str(spec_file), "--contracts", str(contracts_dir), "--json"]
            )
            self.assertEqual(code_default, 0, err_default)
            counts = json.loads(out_default)["warning_counts"]
            self.assertEqual((counts["W1"], counts["W2"], counts["W6"]), (1, 1, 1))

            # --fail-on W1 exits 1 and still prints valid JSON to stdout.
            code_w1, out_w1, err_w1 = _run_cli(
                ["--spec", str(spec_file), "--contracts", str(contracts_dir), "--fail-on", "W1", "--json"]
            )
            self.assertEqual(code_w1, 1)
            self.assertEqual(json.loads(out_w1)["warning_counts"]["W1"], 1)
            self.assertIn("W1=1", err_w1)

            # --fail-on w2, w6 exits 1.
            code_w26, out_w26, err_w26 = _run_cli(
                [
                    "--spec",
                    str(spec_file),
                    "--contracts",
                    str(contracts_dir),
                    "--fail-on",
                    " w2 , w6 ",
                    "--json",
                ]
            )
            self.assertEqual(code_w26, 1)
            self.assertEqual(json.loads(out_w26)["warning_counts"]["W2"], 1)
            self.assertIn("W2=1", err_w26)
            self.assertIn("W6=1", err_w26)

            # --fail-on W3 (count == 0) exits 0.
            code_w3, _, err_w3 = _run_cli(
                ["--spec", str(spec_file), "--contracts", str(contracts_dir), "--fail-on", "W3", "--json"]
            )
            self.assertEqual(code_w3, 0, err_w3)

            # Unknown or empty --fail-on code exits 2 with clear error message.
            for bad_arg in ("W99", "W2,UNKNOWN", ""):
                code_bad, _, err_bad = _run_cli(
                    [
                        "--spec",
                        str(spec_file),
                        "--contracts",
                        str(contracts_dir),
                        "--fail-on",
                        bad_arg,
                    ]
                )
                self.assertEqual(code_bad, 2, f"bad_arg={bad_arg!r}")
                self.assertIn("error:", err_bad)


if __name__ == "__main__":
    unittest.main()
