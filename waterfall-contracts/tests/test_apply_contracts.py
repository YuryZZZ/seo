"""Tests for scripts/apply_contracts_to_spec.py.

Run from the workspace root:

    python3 -m unittest tests.test_apply_contracts
"""

import contextlib
import copy
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True  # keep the workspace free of __pycache__

WORKSPACE = Path(__file__).resolve().parent.parent
SCRIPT = WORKSPACE / "scripts" / "apply_contracts_to_spec.py"

_mod_spec = importlib.util.spec_from_file_location("apply_contracts_to_spec", SCRIPT)
ac = importlib.util.module_from_spec(_mod_spec)
_mod_spec.loader.exec_module(ac)


def _contract(fid, name, purpose, reads, prompt):
    return {
        "field_id": fid,
        "field_name": name,
        "purpose": purpose,
        "reads": reads,
        "output_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["status", "missing", "value"],
            "properties": {
                "status": {"type": "string", "enum": ["OK", "INSUFFICIENT_INPUT"]},
                "missing": {"type": "array", "items": {"type": "string"}},
                "value": {"type": "string"},
            },
        },
        "on_missing_input": "Return INSUFFICIENT_INPUT and list the missing ref.",
        "system_instruction": {
            "role": "You do one thing.",
            "rules": ["Use only the inputs.", "Never guess."],
            "output_rule": "Return one JSON object matching output_schema and nothing else.",
        },
        "dynamic_prompt": prompt,
    }


def _read(ref, required=True):
    return {"ref": ref, "required": required, "why": "test"}


STAGE_L1 = {
    "stage": "L1",
    "contract_version": "1.0",
    "columns": [
        _contract(
            "L1-000", "base", "Parse the brief.",
            [_read("user_input.raw_brief")],
            "Brief: {{user_input.raw_brief}}",
        ),
        _contract(
            "L1-001", "keyword", "Return the keyword.",
            [_read("L1-000.main_keyword")],
            "Keyword: {{L1-000.main_keyword}}",
        ),
        # Reads L1-000 without listing it in depends_on, uses a nested path and a research_brief root.
        _contract(
            "L1-003", "site", "Derive the site.",
            [
                _read("L1-000.evidence.statement"),
                _read("research_brief.own.ranking_url"),
            ],
            "Evidence: {{L1-000.evidence.statement}}\nURL: {{research_brief.own.ranking_url}}",
        ),
    ],
}


def _spec():
    return {
        "spec_version": "test",
        "columns": [
            {
                "field_id": "L1-000",
                "field_name": "base",
                "depends_on": [],
                "upstream_left_to_right_tokens": [],
                "system_instruction": {"objective": "old", "must_do": ["x"]},
                "dynamic_prompt": "old prompt",
                "output_contract": {"output_type": "string", "json_schema": {"type": "string"},
                                    "validation_rule_ids": ["V1"]},
                "validation_rules": ["keep me"],
            },
            {
                "field_id": "L1-001",
                "field_name": "keyword",
                "depends_on": ["L1-000"],
                "upstream_left_to_right_tokens": ["{{row.L1-000.base}}"],
                "system_instruction": {"objective": "old"},
                "dynamic_prompt": "old",
                "output_contract": {"output_type": "string", "json_schema": {}},
                "langfuse_wiring": {"trace": "keep"},
            },
            {
                "field_id": "L1-003",
                "field_name": "site",
                "depends_on": ["L1-000"],
                "upstream_left_to_right_tokens": [],
                "system_instruction": {"objective": "old"},
                "dynamic_prompt": "old",
                "output_contract": {"output_type": "string"},
            },
            # No contract: must come out untouched, but holds one whole-column ref and one deep ref.
            {
                "field_id": "L9-001",
                "field_name": "legacy",
                "depends_on": ["L1-000"],
                "dynamic_prompt": "Legacy {{row.L1-000.base}} and {{row.L1-000.a.b}}",
                "output_contract": {"output_type": "string"},
                "system_instruction": {"objective": "legacy", "must_do": ["y"]},
            },
        ],
    }


class RewriteTests(unittest.TestCase):
    def test_field_id_root_becomes_row_token(self):
        out, _ = ac.apply(_spec(), {"L1": STAGE_L1})
        col = out["columns"][1]
        self.assertEqual(col["dynamic_prompt"], "Keyword: {{row.L1-000.main_keyword}}")

    def test_research_brief_and_user_input_roots_are_kept(self):
        out, _ = ac.apply(_spec(), {"L1": STAGE_L1})
        self.assertEqual(out["columns"][0]["dynamic_prompt"], "Brief: {{user_input.raw_brief}}")
        self.assertIn("URL: {{research_brief.own.ranking_url}}", out["columns"][2]["dynamic_prompt"])

    def test_nested_path_is_rewritten_fully(self):
        out, _ = ac.apply(_spec(), {"L1": STAGE_L1})
        prompt = out["columns"][2]["dynamic_prompt"]
        self.assertIn("Evidence: {{row.L1-000.evidence.statement}}", prompt)
        self.assertEqual(out["columns"][2]["upstream_left_to_right_tokens"],
                         ["{{row.L1-000.evidence.statement}}"])

    def test_upstream_tokens_hold_field_roots_only_sorted(self):
        out, _ = ac.apply(_spec(), {"L1": STAGE_L1})
        self.assertEqual(out["columns"][0]["upstream_left_to_right_tokens"], [])
        self.assertEqual(out["columns"][1]["upstream_left_to_right_tokens"],
                         ["{{row.L1-000.main_keyword}}"])

    def test_unknown_root_is_rejected(self):
        bad = copy.deepcopy(STAGE_L1)
        bad["columns"][1]["dynamic_prompt"] = "Keyword: {{L7-999.value}}"
        with self.assertRaises(ValueError):
            ac.apply(_spec(), {"L1": bad})


class MergeShapeTests(unittest.TestCase):
    def test_system_instruction_output_contract_and_input_contract(self):
        out, _ = ac.apply(_spec(), {"L1": STAGE_L1})
        col = out["columns"][1]
        self.assertEqual(
            list(col["system_instruction"].keys()),
            ["role", "rules", "output_rule", "objective", "on_missing_input", "contract_version"],
        )
        self.assertEqual(col["system_instruction"]["objective"], "Return the keyword.")
        self.assertEqual(col["system_instruction"]["contract_version"], "1.0")
        self.assertNotIn("must_do", col["system_instruction"])

        oc = col["output_contract"]
        self.assertEqual(oc["output_type"], "json")
        self.assertEqual(oc["json_schema"]["$schema"], ac.SCHEMA_URI)
        self.assertEqual(oc["json_schema"]["title"], "L1-001 \u2014 keyword")
        self.assertIn("properties", oc["json_schema"])

        self.assertEqual(col["input_contract"]["contract_version"], "1.0")
        self.assertEqual(col["input_contract"]["reads"], STAGE_L1["columns"][1]["reads"])

    def test_existing_output_contract_keys_and_other_column_keys_are_kept(self):
        out, _ = ac.apply(_spec(), {"L1": STAGE_L1})
        self.assertEqual(out["columns"][0]["output_contract"]["validation_rule_ids"], ["V1"])
        self.assertEqual(out["columns"][0]["validation_rules"], ["keep me"])
        self.assertEqual(out["columns"][1]["langfuse_wiring"], {"trace": "keep"})

    def test_depends_on_is_not_changed(self):
        out, _ = ac.apply(_spec(), {"L1": STAGE_L1})
        self.assertEqual(out["columns"][2]["depends_on"], ["L1-000"])

    def test_warning_when_read_root_not_in_depends_on(self):
        _, log = ac.apply(_spec(), {"L1": STAGE_L1})
        warnings = [line for line in log if line.startswith("WARNING")]
        # L1-003 has depends_on ["L1-000"], so reading L1-000 must not warn.
        # research_brief is never a field_id root, so it must not warn either.
        self.assertFalse(any(w.startswith("WARNING L1-003: reads L1-000") for w in warnings))
        # L1-001 has depends_on [] in a copy where it reads L1-000 -> must warn.
        spec = _spec()
        spec["columns"][1]["depends_on"] = []
        _, log2 = ac.apply(spec, {"L1": STAGE_L1})
        self.assertIn("WARNING L1-001: reads L1-000.main_keyword but L1-000 is not in depends_on", log2)


class IsolationTests(unittest.TestCase):
    def test_input_is_not_mutated(self):
        spec = _spec()
        snapshot = copy.deepcopy(spec)
        contracts = copy.deepcopy({"L1": STAGE_L1})
        ac.apply(spec, contracts)
        self.assertEqual(spec, snapshot)
        self.assertEqual(contracts, {"L1": STAGE_L1})

    def test_columns_without_contract_are_identical(self):
        spec = _spec()
        out, _ = ac.apply(spec, {"L1": STAGE_L1})
        before = json.dumps(spec["columns"][3], ensure_ascii=False)
        after = json.dumps(out["columns"][3], ensure_ascii=False)
        self.assertEqual(before, after)
        self.assertEqual(out["columns"][3], spec["columns"][3])

    def test_idempotent(self):
        once, _ = ac.apply(_spec(), {"L1": STAGE_L1})
        twice, _ = ac.apply(once, {"L1": STAGE_L1})
        self.assertEqual(json.dumps(once, indent=2, ensure_ascii=False),
                         json.dumps(twice, indent=2, ensure_ascii=False))

    def test_key_order_is_preserved(self):
        out, _ = ac.apply(_spec(), {"L1": STAGE_L1})
        self.assertEqual(list(out.keys())[-1], "contracts_applied")
        self.assertEqual(list(out["columns"][1].keys())[:5],
                         ["field_id", "field_name", "depends_on", "upstream_left_to_right_tokens",
                          "system_instruction"])


class SummaryTests(unittest.TestCase):
    def test_summary_counts(self):
        out, _ = ac.apply(_spec(), {"L1": STAGE_L1})
        summary = out["contracts_applied"]
        self.assertEqual(summary["contract_version"], "1.0")
        self.assertEqual(summary["stages"], ["L1"])
        self.assertEqual(summary["columns_with_contract"], 3)
        self.assertEqual(summary["columns_without_contract"], 1)
        # L1-000: 1 read, L1-001: 1 read, L1-003: 2 reads
        self.assertEqual(summary["field_level_refs"], 4)
        # L9-001 holds {{row.L1-000.base}} (one segment) and {{row.L1-000.a.b}} (two segments)
        self.assertEqual(summary["whole_column_refs_remaining"], 1)

    def test_mixed_contract_versions_rejected(self):
        other = copy.deepcopy(STAGE_L1)
        other["stage"] = "L2"
        other["contract_version"] = "2.0"
        other["columns"] = []
        with self.assertRaises(ValueError):
            ac.apply(_spec(), {"L1": STAGE_L1, "L2": other})


class CliTests(unittest.TestCase):
    def _write_inputs(self, tmp):
        spec_path = os.path.join(tmp, "spec.json")
        contracts_dir = os.path.join(tmp, "contracts")
        os.mkdir(contracts_dir)
        with open(spec_path, "w", encoding="utf-8") as fh:
            json.dump(_spec(), fh, indent=2, ensure_ascii=False)
        with open(os.path.join(contracts_dir, "L1.json"), "w", encoding="utf-8") as fh:
            json.dump(STAGE_L1, fh, indent=2, ensure_ascii=False)
        return spec_path, contracts_dir

    def test_refuses_output_equal_to_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path, contracts_dir = self._write_inputs(tmp)
            with open(spec_path, "rb") as fh:
                before = fh.read()
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = ac.main([spec_path, contracts_dir, spec_path])
            self.assertEqual(code, 2)
            self.assertIn("refusing", err.getvalue())
            with open(spec_path, "rb") as fh:
                self.assertEqual(fh.read(), before)

    def test_cli_writes_new_file_and_leaves_input_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path, contracts_dir = self._write_inputs(tmp)
            with open(spec_path, "rb") as fh:
                before = fh.read()
            output_path = os.path.join(tmp, "out.json")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = ac.main([spec_path, contracts_dir, output_path])
            self.assertEqual(code, 0)
            with open(spec_path, "rb") as fh:
                self.assertEqual(fh.read(), before)
            with open(output_path, encoding="utf-8") as fh:
                written = json.load(fh)
            self.assertEqual(written["contracts_applied"]["columns_with_contract"], 3)
            self.assertIn('"columns_with_contract": 3', out.getvalue())


if __name__ == "__main__":
    unittest.main()
