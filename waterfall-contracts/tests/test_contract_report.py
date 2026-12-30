"""Tests for scripts/contract_report.py. Run from the workspace root:

    python3 -m unittest tests.test_contract_report
"""

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True  # keep the workspace free of __pycache__

WORKSPACE = Path(__file__).resolve().parent.parent
SCRIPT = WORKSPACE / "scripts" / "contract_report.py"
REAL_SPEC = WORKSPACE / "spec" / "spec.json"
if not REAL_SPEC.exists():  # in the repo the spec lives one folder up
    for _candidate in (
        WORKSPACE.parent / "full_enterprise_waterfall_v4_8_audit_clean.json",
        WORKSPACE.parent / "full_enterprise_waterfall_v4_8_17_complete_review.json",
    ):
        if _candidate.exists():
            REAL_SPEC = _candidate
            break
REAL_CONTRACTS = WORKSPACE / "contracts"
REAL_BRIEF = WORKSPACE / "spec" / "BRIEF_FIELDS.md"

_spec = importlib.util.spec_from_file_location("contract_report", SCRIPT)
cr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cr)


def spec_col(fid, level, dp="", si=None):
    return {
        "field_id": fid,
        "field_name": fid.lower(),
        "waterfall_level": level,
        "dynamic_prompt": dp,
        "system_instruction": si or {"rules": []},
    }


def contract(fid, reads=(), props=None, required=None, rules=()):
    props = props if props is not None else {"value": {"type": "string"}}
    base = {"status": {"type": "string", "enum": ["OK", "INSUFFICIENT_INPUT"]}, "missing": {"type": "array", "items": {"type": "string"}}}
    base.update(props)
    req = required if required is not None else ["status", "missing"] + list(props)
    return {
        "field_id": fid,
        "field_name": fid.lower(),
        "reads": [{"ref": r, "required": True, "why": "x"} for r in reads],
        "output_schema": {"type": "object", "additionalProperties": False, "required": req, "properties": base},
        "system_instruction": {"role": "r", "rules": list(rules), "output_rule": "o"},
        "dynamic_prompt": "",
    }


def codes(report, fid=None):
    return [w["code"] for w in report["warnings"] if fid is None or w["field_id"] == fid]


def clean_contract(fid):
    """A contract that triggers no warning."""
    return contract(fid, props={"value": {"type": "string", "enum": ["a", "b"]}}, rules=[])


class CoverageTests(unittest.TestCase):
    def test_coverage_math_per_stage_and_overall(self):
        spec = [spec_col("L1-000", 1), spec_col("L1-001", 1), spec_col("L2-101", 2)]
        report = cr.build_report(spec, {"L1": [clean_contract("L1-000")]}, set())
        s1 = report["coverage"]["stages"]["L1"]
        self.assertEqual((s1["in_spec"], s1["with_contract"], s1["percent"]), (2, 1, 50.0))
        self.assertEqual(s1["without_contract"], ["L1-001"])
        s2 = report["coverage"]["stages"]["L2"]
        self.assertEqual((s2["in_spec"], s2["with_contract"], s2["percent"]), (1, 0, 0.0))
        o = report["coverage"]["overall"]
        self.assertEqual((o["in_spec"], o["with_contract"], o["percent"]), (3, 1, 33.3))

    def test_contract_outside_spec_is_listed(self):
        report = cr.build_report([spec_col("L1-000", 1)], {"L1": [clean_contract("L9-999")]}, set())
        self.assertEqual(report["coverage"]["contracts_not_in_spec"], ["L9-999"])


class LegacyTokenTests(unittest.TestCase):
    def test_counts_tokens_in_uncontracted_columns_only(self):
        spec = [
            spec_col(
                "L1-001", 1,
                dp="a {{row.L1-000.excel_base_brief}} b {{row.L1-000.excel_base_brief}}",
                si={"rules": ["see {{row.L1-000.excel_base_brief}}"]},
            ),
            spec_col("L1-002", 1, dp="{{row.L1-000.x}}"),  # will be contracted: not counted
            spec_col("L1-000", 1),
        ]
        report = cr.build_report(spec, {"L1": [contract("L1-002")]}, set())
        legacy = report["legacy_refs"]
        self.assertEqual(legacy["dynamic_prompt"], 2)
        self.assertEqual(legacy["system_instruction"], 1)
        self.assertEqual(legacy["total"], 3)
        self.assertEqual(legacy["by_stage"], {"L1": 3})
        self.assertEqual([c["field_id"] for c in legacy["columns"]], ["L1-001"])

    def test_non_whole_column_refs_are_not_counted(self):
        spec = [spec_col("L1-001", 1, dp="{{row.L1-000.a.b}} {{keyword}}")]
        report = cr.build_report(spec, {}, set())
        self.assertEqual(report["legacy_refs"]["total"], 0)


class DataFlowTests(unittest.TestCase):
    def setUp(self):
        self.producer = contract("L1-001", props={"value": {"type": "string"}, "extra": {"type": "string"}, "status_note": {"type": "string"}})
        self.reader = contract("L2-101", reads=["L1-001.value"])

    def test_reads_are_mapped_to_output_properties(self):
        spec = [spec_col("L1-001", 1), spec_col("L2-101", 2)]
        report = cr.build_report(spec, {"L1": [self.producer], "L2": [self.reader]}, set())
        edges = {(e["producer"], e["output"]): e["readers"] for e in report["data_flow"]["edges"]}
        self.assertEqual(edges[("L1-001", "value")], ["L2-101"])
        self.assertEqual(edges[("L1-001", "extra")], [])

    def test_status_and_missing_are_never_outputs(self):
        spec = [spec_col("L1-001", 1)]
        report = cr.build_report(spec, {"L1": [self.producer]}, set())
        outs = {e["output"] for e in report["data_flow"]["edges"]}
        self.assertNotIn("status", outs)
        self.assertNotIn("missing", outs)
        unread = report["data_flow"]["unread_outputs"]
        self.assertTrue(all(u["output"] not in ("status", "missing") for u in unread["pending"] + unread["suspicious"]))

    def test_unread_is_pending_when_downstream_not_fully_contracted(self):
        spec = [spec_col("L1-001", 1), spec_col("L2-101", 2), spec_col("L3-101", 3)]
        report = cr.build_report(spec, {"L1": [self.producer]}, set())
        unread = report["data_flow"]["unread_outputs"]
        self.assertEqual(unread["suspicious"], [])
        self.assertIn("extra", [u["output"] for u in unread["pending"]])

    def test_unread_is_suspicious_when_everything_downstream_is_contracted(self):
        spec = [spec_col("L1-001", 1), spec_col("L2-101", 2)]
        report = cr.build_report(spec, {"L1": [self.producer], "L2": [self.reader]}, set())
        unread = report["data_flow"]["unread_outputs"]
        # L2 is the last stage, so its own unread output also counts (vacuous downstream).
        self.assertEqual(
            [(u["producer"], u["output"]) for u in unread["suspicious"]],
            [("L1-001", "extra"), ("L1-001", "status_note"), ("L2-101", "value")],
        )
        self.assertEqual(unread["pending"], [])

    def test_dangling_read_of_missing_output_is_reported(self):
        reader = contract("L2-101", reads=["L1-001.nope"])
        spec = [spec_col("L1-001", 1), spec_col("L2-101", 2)]
        report = cr.build_report(spec, {"L1": [self.producer], "L2": [reader]}, set())
        self.assertEqual(report["data_flow"]["dangling_reads"][0]["ref"], "L1-001.nope")

    def test_fan_in_threshold_is_more_than_ten(self):
        many = contract("L2-101", reads=[f"research_brief.keyword"] * 11)
        few = contract("L2-102", reads=[f"research_brief.keyword"] * 10)
        spec = [spec_col("L2-101", 2), spec_col("L2-102", 2)]
        report = cr.build_report(spec, {"L2": [many, few]}, set())
        self.assertEqual(report["fan_in"], [{"field_id": "L2-101", "reads": 11}])


class WarningTests(unittest.TestCase):
    NULLABLE = {"research_brief.country"}

    def test_w1_fires_on_required_nullable_brief_read(self):
        c = contract("L2-101", reads=["research_brief.country"])
        self.assertIn("W1", codes(cr.build_report([], {"L2": [c]}, self.NULLABLE), "L2-101"))

    def test_w1_fires_on_required_missing_data(self):
        c = contract("L2-101", reads=["research_brief.missing_data"])
        self.assertIn("W1", codes(cr.build_report([], {"L2": [c]}, cr.nullable_brief_paths_from_text("")), "L2-101"))

    def test_w1_silent_when_read_optional_or_not_nullable(self):
        optional = contract("L2-101", reads=[])
        optional["reads"] = [{"ref": "research_brief.country", "required": False, "why": "x"}]
        clean = contract("L2-102", reads=["research_brief.keyword"])
        report = cr.build_report([], {"L2": [optional, clean]}, self.NULLABLE)
        self.assertNotIn("W1", codes(report))

    def test_brief_parser_picks_up_or_null_lines(self):
        text = "- research_brief.country   string or null\n- research_brief.keyword   string\n- research_brief.own.positions   object: x -> position or null\n"
        found = cr.parse_nullable_brief_paths(text)
        self.assertEqual(found, {"research_brief.country", "research_brief.own.positions"})

    def test_w2_fires_on_rule_mentioning_unread_ref(self):
        c = contract("L2-101", reads=["L1-001.value"], rules=["Use research_brief.serp.engines for results.", "Use L1-001.value."])
        report = cr.build_report([], {"L2": [c]}, set())
        msgs = [w["message"] for w in report["warnings"] if w["code"] == "W2"]
        self.assertEqual(len(msgs), 1)
        self.assertIn("research_brief.serp.engines", msgs[0])

    def test_w2_silent_when_rule_refs_are_read(self):
        c = contract("L2-101", reads=["research_brief.serp.engines", "L1-001.value"], rules=["Use research_brief.serp.engines and L1-001.value."])
        self.assertNotIn("W2", codes(cr.build_report([], {"L2": [c]}, set())))

    def test_w3_fires_on_string_status_without_enum(self):
        c = contract("L2-101", props={"value": {"type": "string"}, "risk_level": {"type": "string"}})
        self.assertIn("W3", codes(cr.build_report([], {"L2": [c]}, set()), "L2-101"))

    def test_w3_silent_with_enum(self):
        c = contract("L2-101", props={"risk_level": {"type": "string", "enum": ["low", "high"]}})
        self.assertNotIn("W3", codes(cr.build_report([], {"L2": [c]}, set())))

    def test_w4_fires_on_fact_array_of_strings(self):
        c = contract("L2-101", props={"competitor_gaps": {"type": "array", "items": {"type": "string"}}})
        self.assertIn("W4", codes(cr.build_report([], {"L2": [c]}, set()), "L2-101"))

    def test_w4_silent_on_objects_with_source_ref(self):
        items = {"type": "object", "additionalProperties": False, "required": ["claim", "source_ref"], "properties": {"claim": {"type": "string"}, "source_ref": {"type": "string"}}}
        c = contract("L2-101", props={"competitor_gaps": {"type": "array", "items": items}})
        self.assertNotIn("W4", codes(cr.build_report([], {"L2": [c]}, set())))

    def test_w5_fires_on_object_items_without_source_ref(self):
        items = {"type": "object", "additionalProperties": False, "required": ["claim"], "properties": {"claim": {"type": "string"}}}
        c = contract("L2-101", props={"items": {"type": "array", "items": items}})
        self.assertIn("W5", codes(cr.build_report([], {"L2": [c]}, set()), "L2-101"))

    def test_w5_silent_when_source_ref_present(self):
        items = {"type": "object", "additionalProperties": False, "required": ["claim", "source_ref"], "properties": {"claim": {"type": "string"}, "source_ref": {"type": "string"}}}
        c = contract("L2-101", props={"items": {"type": "array", "items": items}})
        self.assertNotIn("W5", codes(cr.build_report([], {"L2": [c]}, set())))

    def test_w6_fires_on_required_non_nullable_number(self):
        c = contract("L2-101", props={"cvr_pct": {"type": "number"}})
        self.assertIn("W6", codes(cr.build_report([], {"L2": [c]}, set()), "L2-101"))

    def test_w6_silent_when_nullable_or_optional(self):
        nullable = contract("L2-101", props={"cvr_pct": {"type": ["number", "null"]}})
        optional = contract("L2-102", props={"cvr_pct": {"type": "number"}}, required=["status", "missing"])
        report = cr.build_report([], {"L2": [nullable, optional]}, set())
        self.assertNotIn("W6", codes(report))

    def test_clean_contract_triggers_no_warning(self):
        report = cr.build_report([spec_col("L2-101", 2)], {"L2": [clean_contract("L2-101")]}, set())
        self.assertEqual(report["warnings"], [])
        self.assertEqual(report["warning_counts"], {c: 0 for c in cr.WARNING_CODES})


class CliTests(unittest.TestCase):
    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cr.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_unreadable_spec_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = self._run(["--spec", str(Path(tmp) / "missing.json"), "--contracts", tmp])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_json_and_md_output_on_small_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "spec.json").write_text(json.dumps({"columns": [spec_col("L1-000", 1)]}), encoding="utf-8")
            contracts = root / "contracts"
            contracts.mkdir()
            (contracts / "L1.json").write_text(json.dumps({"stage": "L1", "columns": [clean_contract("L1-000")]}), encoding="utf-8")
            md = root / "out.md"
            code, out, _ = self._run(["--spec", str(root / "spec.json"), "--contracts", str(contracts), "--json", "--md", str(md)])
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(data["coverage"]["overall"]["percent"], 100.0)
            self.assertTrue(md.read_text(encoding="utf-8").startswith("## Coverage per stage"))

    @unittest.skipUnless(REAL_SPEC.exists() and REAL_CONTRACTS.is_dir(), "real workspace not present")
    def test_real_workspace_runs(self):
        argv = ["--spec", str(REAL_SPEC), "--contracts", str(REAL_CONTRACTS), "--json"]
        if REAL_BRIEF.is_file():
            argv += ["--brief", str(REAL_BRIEF)]
        code, out, _ = self._run(argv)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["coverage"]["overall"]["in_spec"], 60)


if __name__ == "__main__":
    unittest.main()
