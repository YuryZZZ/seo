"""Tests for scripts/validate_contracts.py. Run from the workspace root:

    python -m unittest discover -s tests
"""

import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True  # keep the workspace free of __pycache__

WORKSPACE = Path(__file__).resolve().parent.parent
SCRIPT = WORKSPACE / "scripts" / "validate_contracts.py"
REAL_SPEC = WORKSPACE / "spec" / "spec.json"
if not REAL_SPEC.exists():      # in the repo the spec lives one folder up
    _alts = sorted(WORKSPACE.parent.glob("full_enterprise_waterfall_*_audit_patched.json"))
    if _alts:
        REAL_SPEC = _alts[-1]

_mod_spec = importlib.util.spec_from_file_location("validate_contracts", SCRIPT)
vc = importlib.util.module_from_spec(_mod_spec)
_mod_spec.loader.exec_module(vc)

BRIEF_PATHS = {"research_brief.keyword", "research_brief.serp.engines"}
STATUS_PROPS = {
    "status": {"type": "string", "enum": ["OK", "INSUFFICIENT_INPUT"]},
    "missing": {"type": "array", "items": {"type": "string"}},
}


def spec_columns():
    return [
        {
            "field_id": "L1-000",
            "field_name": "excel_base_brief",
            "depends_on": [],
            "output_contract": {"output_type": "json", "json_schema": {"required": ["keyword"]}},
        },
        {
            "field_id": "L1-001",
            "field_name": "content_type_profile",
            "depends_on": ["L1-000"],
            "output_contract": {"output_type": "string", "json_schema": None},
        },
        {
            "field_id": "L2-101",
            "field_name": "search_intent",
            "depends_on": ["L1-001"],
            "output_contract": {"output_type": "string", "json_schema": None},
        },
    ]


def string_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["status", "missing", "value"],
        "properties": {**copy.deepcopy(STATUS_PROPS), "value": {"type": "string"}},
    }


def json_keyword_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["status", "missing", "keyword"],
        "properties": {**copy.deepcopy(STATUS_PROPS), "keyword": {"type": "string"}},
    }


def make_reads(*pairs):
    return [{"ref": ref, "required": True, "why": why} for ref, why in pairs]


def set_reads(col, reads):
    """Replace reads and rebuild dynamic_prompt so R7 stays consistent."""
    col["reads"] = reads
    col["dynamic_prompt"] = "\n".join("Input: " + "{{" + r["ref"] + "}}" for r in reads)


def make_column(field_id, field_name, reads, schema):
    col = {
        "field_id": field_id,
        "field_name": field_name,
        "purpose": "Decides one thing for the test.",
        "reads": [],
        "output_schema": schema,
        "on_missing_input": "Return INSUFFICIENT_INPUT and list the missing refs.",
        "system_instruction": {
            "role": "Test column role.",
            "rules": ["Use only the inputs."],
            "output_rule": "Return one JSON object matching output_schema and nothing else.",
        },
        "dynamic_prompt": "",
    }
    set_reads(col, reads)
    return col


def valid_contracts():
    l1_000 = make_column(
        "L1-000",
        "excel_base_brief",
        make_reads(("user_input.keyword", "the keyword to base the brief on")),
        json_keyword_schema(),
    )
    l1_001 = make_column(
        "L1-001",
        "content_type_profile",
        make_reads(
            ("L1-000.keyword", "the keyword to label"),
            ("research_brief.keyword", "cross-check against the brief"),
        ),
        string_schema(),
    )
    l2_101 = make_column(
        "L2-101",
        "search_intent",
        make_reads(("L1-001.value", "the profile to classify intent from")),
        string_schema(),
    )
    return {
        "L1": {"stage": "L1", "contract_version": "1.0", "columns": [l1_000, l1_001]},
        "L2": {"stage": "L2", "contract_version": "1.0", "columns": [l2_101]},
    }


def rules_for(contracts, spec=None, brief=BRIEF_PATHS):
    return {f["rule"] for f in vc.validate(spec or spec_columns(), contracts, brief)}


def l1_col(contracts, index):
    return contracts["L1"]["columns"][index]


class ValidExampleTests(unittest.TestCase):
    def test_valid_two_stage_example_has_no_failures_or_notes(self):
        findings, notes = vc.validate_with_notes(spec_columns(), valid_contracts(), BRIEF_PATHS)
        self.assertEqual(findings, [])
        self.assertEqual(notes, [])

    def test_unloaded_upstream_stage_gives_note_not_failure(self):
        contracts = {"L2": valid_contracts()["L2"]}
        findings, notes = vc.validate_with_notes(spec_columns(), contracts, BRIEF_PATHS)
        self.assertEqual(findings, [])
        self.assertTrue(any(n["rule"] == "R2" for n in notes))

    def test_array_items_path_resolves(self):
        contracts = valid_contracts()
        topics = {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name"],
                "properties": {"name": {"type": "string"}},
            },
        }
        l1_000 = l1_col(contracts, 0)
        l1_000["output_schema"]["properties"]["topics"] = topics
        l1_000["output_schema"]["required"].append("topics")
        reads = l1_col(contracts, 1)["reads"] + make_reads(("L1-000.topics.name", "topic names"))
        set_reads(l1_col(contracts, 1), reads)
        findings, _ = vc.validate_with_notes(spec_columns(), contracts, BRIEF_PATHS)
        self.assertNotIn("R2", {f["rule"] for f in findings})


class ParseBriefTests(unittest.TestCase):
    def test_extracts_only_bulleted_research_brief_paths(self):
        text = (
            "# header\n"
            "- research_brief.keyword                      string\n"
            "- research_brief.serp.engines                 object: engine name -> list\n"
            "If a field is named in research_brief.missing_data, it is unusable.\n"
        )
        self.assertEqual(
            vc.parse_brief_fields(text),
            {"research_brief.keyword", "research_brief.serp.engines"},
        )

    def test_real_brief_file_yields_known_paths(self):
        text = (WORKSPACE / "spec" / "BRIEF_FIELDS.md").read_text(encoding="utf-8")
        paths = vc.parse_brief_fields(text)
        self.assertIn("research_brief.keyword", paths)
        self.assertIn("research_brief.competitors", paths)
        self.assertTrue(all(p.startswith("research_brief.") for p in paths))


class RuleTests(unittest.TestCase):
    def test_R0_missing_column_key(self):
        c = valid_contracts()
        del l1_col(c, 0)["purpose"]
        self.assertIn("R0", rules_for(c))

    def test_R0_missing_file_key(self):
        c = valid_contracts()
        del c["L1"]["stage"]
        self.assertIn("R0", rules_for(c))

    def test_R0b_missing_column(self):
        c = valid_contracts()
        del c["L1"]["columns"][1]
        self.assertIn("R0b", rules_for(c))

    def test_R0b_out_of_order(self):
        c = valid_contracts()
        c["L1"]["columns"].reverse()
        self.assertIn("R0b", rules_for(c))

    def test_R0b_extra_column(self):
        c = valid_contracts()
        c["L1"]["columns"].append(
            make_column("L1-999", "not_in_spec", make_reads(("L1-000.keyword", "x")), string_schema())
        )
        self.assertIn("R0b", rules_for(c))

    def test_R0b_field_name_mismatch(self):
        c = valid_contracts()
        l1_col(c, 1)["field_name"] = "renamed_column"
        self.assertIn("R0b", rules_for(c))

    def test_R1_bare_root(self):
        c = valid_contracts()
        set_reads(l1_col(c, 1), make_reads(("L1-000", "bare root"), ("research_brief.keyword", "x")))
        self.assertIn("R1", rules_for(c))

    def test_R1_user_input_outside_L1_000(self):
        c = valid_contracts()
        set_reads(l1_col(c, 1), make_reads(("user_input.keyword", "not allowed here"), ("research_brief.keyword", "x")))
        self.assertIn("R1", rules_for(c))

    def test_R1_research_brief_path_not_in_brief(self):
        c = valid_contracts()
        set_reads(l1_col(c, 1), make_reads(("L1-000.keyword", "x"), ("research_brief.invented_field", "x")))
        self.assertIn("R1", rules_for(c))

    def test_R1_root_not_in_depends_on(self):
        c = valid_contracts()
        set_reads(c["L2"]["columns"][0],
                  make_reads(("L1-000.keyword", "skips L1-001, which L2-101 depends on")))
        self.assertIn("R1", rules_for(c))

    def test_R2_ref_does_not_resolve(self):
        c = valid_contracts()
        set_reads(c["L2"]["columns"][0], make_reads(("L1-001.nonexistent", "no such field")))
        self.assertIn("R2", rules_for(c))

    def test_R2_ref_into_string_value_does_not_resolve(self):
        c = valid_contracts()
        set_reads(c["L2"]["columns"][0], make_reads(("L1-001.value.deeper", "a string has no properties")))
        self.assertIn("R2", rules_for(c))

    def test_R3_string_output_extra_property(self):
        c = valid_contracts()
        l1_col(c, 1)["output_schema"]["properties"]["extra"] = {"type": "string"}
        self.assertIn("R3", rules_for(c))

    def test_R4_spec_required_key_missing(self):
        c = valid_contracts()
        schema = l1_col(c, 0)["output_schema"]
        del schema["properties"]["keyword"]
        schema["required"].remove("keyword")
        self.assertIn("R4", rules_for(c))

    def test_R5_root_object_not_closed(self):
        c = valid_contracts()
        l1_col(c, 0)["output_schema"]["additionalProperties"] = True
        self.assertIn("R5", rules_for(c))

    def test_R5_nested_object_without_required(self):
        c = valid_contracts()
        l1_col(c, 0)["output_schema"]["properties"]["meta"] = {
            "type": "object",
            "additionalProperties": False,
            "properties": {"a": {"type": "string"}},
        }
        self.assertIn("R5", rules_for(c))

    def test_R6_status_enum_changed(self):
        c = valid_contracts()
        l1_col(c, 1)["output_schema"]["properties"]["status"]["enum"] = ["OK"]
        self.assertIn("R6", rules_for(c))

    def test_R6_missing_not_required(self):
        c = valid_contracts()
        l1_col(c, 1)["output_schema"]["required"].remove("missing")
        self.assertIn("R6", rules_for(c))

    def test_R7_dynamic_prompt_token_mismatch(self):
        c = valid_contracts()
        l1_col(c, 1)["dynamic_prompt"] += "\nExtra: {{research_brief.keyword}}"
        l1_col(c, 1)["dynamic_prompt"] += "\nExtra: {{research_brief.serp.engines}}"
        self.assertIn("R7", rules_for(c))

    def test_R7_system_instruction_has_token(self):
        c = valid_contracts()
        l1_col(c, 1)["system_instruction"]["rules"].append("Use {{research_brief.keyword}} here.")
        self.assertIn("R7", rules_for(c))

    def test_R9_empty_why(self):
        c = valid_contracts()
        l1_col(c, 1)["reads"][0]["why"] = "   "
        self.assertIn("R9", rules_for(c))

    def test_R9_duplicate_ref(self):
        c = valid_contracts()
        dup = copy.deepcopy(l1_col(c, 1)["reads"][0])
        set_reads(l1_col(c, 1), l1_col(c, 1)["reads"] + [dup])
        self.assertIn("R9", rules_for(c))

    def test_R10_vendor_word(self):
        c = valid_contracts()
        l1_col(c, 1)["on_missing_input"] = "Ask Claude to fill the gap."
        self.assertIn("R10", rules_for(c))


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), *args],
            capture_output=True,
            text=True,
            cwd=str(WORKSPACE),
        )

    def test_real_spec_with_empty_contracts_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = self.run_cli("--spec", str(REAL_SPEC), "--contracts", tmp)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("0 passed, 0 failed", proc.stdout)

    def test_json_output_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = self.run_cli("--spec", str(REAL_SPEC), "--contracts", tmp, "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(set(data), {"summary", "failures", "notes"})
        self.assertEqual(data["failures"], [])

    def test_failing_contract_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "L1.json"), "w", encoding="utf-8") as fh:
                json.dump({"stage": "L1", "contract_version": "1.0", "columns": []}, fh)
            proc = self.run_cli("--spec", str(REAL_SPEC), "--contracts", tmp)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("FAIL L1-000 R0b", proc.stdout)

    def test_missing_required_argument_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = self.run_cli("--contracts", tmp)
        self.assertEqual(proc.returncode, 2)

    def test_unreadable_spec_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = self.run_cli("--spec", os.path.join(tmp, "missing.json"), "--contracts", tmp)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
