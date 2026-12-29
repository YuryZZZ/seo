"""Tests for upstream INSUFFICIENT_INPUT handling in the harness and the N1 validator note.

Run from the workspace root:

    python3 -m unittest tests.test_upstream_status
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from harness.prompt import NOT_PROVIDED, build  # noqa: E402
from harness.runner import run_column, run_stage  # noqa: E402

_VALIDATOR_PATH = os.path.join(ROOT, "scripts", "validate_contracts.py")
_spec = importlib.util.spec_from_file_location("validate_contracts", _VALIDATOR_PATH)
vc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vc)

INSUFFICIENT = "INSUFFICIENT_INPUT"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _flag_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["status", "missing", "flag", "count", "value"],
        "properties": {
            "status": {"type": "string", "enum": ["OK", INSUFFICIENT]},
            "missing": {"type": "array", "items": {"type": "string"}},
            "flag": {"type": "boolean"},
            "count": {"type": "integer"},
            "value": {"type": "string"},
        },
    }


def _contract(field_id, reads, prompt):
    return {
        "field_id": field_id,
        "field_name": "test_" + field_id.lower().replace("-", "_"),
        "purpose": "Test column.",
        "reads": reads,
        "output_schema": _flag_schema(),
        "on_missing_input": "Return INSUFFICIENT_INPUT.",
        "system_instruction": {
            "role": "You process one test input.",
            "rules": ["Use only the given inputs."],
            "output_rule": "Return one JSON object matching output_schema and nothing else.",
        },
        "dynamic_prompt": prompt,
    }


def _read(ref, required, why="test input"):
    return {"ref": ref, "required": required, "why": why}


def _ok_reply(value="ok result"):
    return json.dumps({"status": "OK", "missing": [], "flag": True, "count": 1, "value": value})


def _insufficient_upstream():
    """Context entry for an upstream column that returned INSUFFICIENT_INPUT: placeholders only."""
    return {"status": INSUFFICIENT, "missing": ["L1-001.value"], "flag": False, "count": 0, "value": ""}


def _raising_model(system, user):
    raise AssertionError("the model must not be called")


class RecordingModel:
    def __init__(self, reply):
        self.reply = reply
        self.users = []

    def __call__(self, system, user):
        self.users.append(user)
        return self.reply


# ---------------------------------------------------------------------------
# Harness: required reads
# ---------------------------------------------------------------------------

class RequiredUpstreamInsufficientTests(unittest.TestCase):

    def test_required_false_from_insufficient_upstream_skips_model(self):
        contract = _contract("L2-102", [_read("L2-101.flag", True)], "Flag: {{L2-101.flag}}")
        context = {"L2-101": _insufficient_upstream()}
        result = run_column(contract, context, _raising_model)
        self.assertFalse(result["called_model"])
        self.assertEqual(result["output"]["status"], INSUFFICIENT)
        self.assertEqual(result["output"]["missing"], ["L2-101.flag"])
        self.assertEqual(result["upstream_insufficient"], ["L2-101"])
        self.assertEqual(result["schema_errors"], [])
        self.assertTrue(result["passed"])

    def test_required_zero_from_insufficient_upstream_skips_model(self):
        contract = _contract("L2-102", [_read("L2-101.count", True)], "Count: {{L2-101.count}}")
        context = {"L2-101": _insufficient_upstream()}
        result = run_column(contract, context, _raising_model)
        self.assertFalse(result["called_model"])
        self.assertEqual(result["output"]["missing"], ["L2-101.count"])
        self.assertEqual(result["upstream_insufficient"], ["L2-101"])

    def test_build_reports_placeholder_required_read_as_missing(self):
        contract = _contract("L2-102", [_read("L2-101.flag", True)], "Flag: {{L2-101.flag}}")
        built = build(contract, {"L2-101": _insufficient_upstream()})
        self.assertEqual(built["missing_required"], ["L2-101.flag"])
        self.assertEqual(built["used_refs"], [])
        self.assertEqual(built["upstream_insufficient"], ["L2-101"])


# ---------------------------------------------------------------------------
# Harness: optional reads
# ---------------------------------------------------------------------------

class OptionalUpstreamInsufficientTests(unittest.TestCase):

    def _contract(self):
        reads = [
            _read("L2-101.flag", False),
            _read("L2-101.count", False),
            _read("L2-101.value", False),
        ]
        prompt = "Flag: {{L2-101.flag}}\nCount: {{L2-101.count}}\nValue: {{L2-101.value}}"
        return _contract("L2-102", reads, prompt)

    def test_optional_reads_render_not_provided(self):
        built = build(self._contract(), {"L2-101": _insufficient_upstream()})
        self.assertEqual(
            built["user"],
            f"Flag: {NOT_PROVIDED}\nCount: {NOT_PROVIDED}\nValue: {NOT_PROVIDED}",
        )
        self.assertEqual(built["missing_required"], [])
        self.assertEqual(built["used_refs"], [])
        self.assertEqual(built["upstream_insufficient"], ["L2-101"])

    def test_model_sees_not_provided_and_never_the_placeholder(self):
        model = RecordingModel(_ok_reply())
        result = run_column(self._contract(), {"L2-101": _insufficient_upstream()}, model)
        self.assertTrue(result["called_model"])
        self.assertEqual(len(model.users), 1)
        self.assertNotIn("false", model.users[0])
        self.assertNotIn("Count: 0", model.users[0])
        self.assertEqual(result["upstream_insufficient"], ["L2-101"])

    def test_real_text_in_insufficient_upstream_is_still_not_provided(self):
        context = {"L2-101": {"status": INSUFFICIENT, "missing": ["L1-001.value"],
                              "flag": False, "count": 0, "value": "leftover text from earlier"}}
        built = build(self._contract(), context)
        self.assertNotIn("leftover text", built["user"])
        self.assertIn(NOT_PROVIDED, built["user"])


# ---------------------------------------------------------------------------
# Harness: OK upstream is unchanged
# ---------------------------------------------------------------------------

class OkUpstreamUnchangedTests(unittest.TestCase):

    def test_ok_upstream_false_and_zero_pass_through_required(self):
        reads = [_read("L2-101.flag", True), _read("L2-101.count", True)]
        contract = _contract("L2-102", reads, "Flag: {{L2-101.flag}}\nCount: {{L2-101.count}}")
        context = {"L2-101": {"status": "OK", "missing": [], "flag": False, "count": 0, "value": "x"}}
        model = RecordingModel(_ok_reply())
        result = run_column(contract, context, model)
        self.assertTrue(result["called_model"])
        self.assertEqual(model.users, ["Flag: false\nCount: 0"])
        self.assertEqual(result["upstream_insufficient"], [])
        self.assertEqual(result["schema_errors"], [])
        self.assertTrue(result["passed"])

    def test_ok_upstream_false_optional_is_rendered_as_value(self):
        contract = _contract("L2-102", [_read("L2-101.flag", False)], "Flag: {{L2-101.flag}}")
        context = {"L2-101": {"status": "OK", "missing": [], "flag": False, "count": 0, "value": "x"}}
        built = build(contract, context)
        self.assertEqual(built["user"], "Flag: false")
        self.assertEqual(built["used_refs"], ["L2-101.flag"])
        self.assertEqual(built["upstream_insufficient"], [])


# ---------------------------------------------------------------------------
# Harness: other roots and absent roots
# ---------------------------------------------------------------------------

class OtherRootTests(unittest.TestCase):

    def test_research_brief_root_is_unaffected_by_status_word(self):
        contract = _contract("L2-102", [_read("research_brief.flag", True)], "Flag: {{research_brief.flag}}")
        context = {"research_brief": {"status": INSUFFICIENT, "flag": False}}
        model = RecordingModel(_ok_reply())
        result = run_column(contract, context, model)
        self.assertTrue(result["called_model"])
        self.assertEqual(model.users, ["Flag: false"])
        self.assertEqual(result["upstream_insufficient"], [])

    def test_user_input_root_is_unaffected_by_status_word(self):
        contract = _contract("L2-102", [_read("user_input.flag", True)], "Flag: {{user_input.flag}}")
        context = {"user_input": {"status": INSUFFICIENT, "flag": False}}
        model = RecordingModel(_ok_reply())
        result = run_column(contract, context, model)
        self.assertTrue(result["called_model"])
        self.assertEqual(model.users, ["Flag: false"])
        self.assertEqual(result["upstream_insufficient"], [])

    def test_absent_root_behaves_as_before(self):
        contract = _contract("L2-102", [_read("L2-999.flag", True)], "Flag: {{L2-999.flag}}")
        result = run_column(contract, {}, _raising_model)
        self.assertFalse(result["called_model"])
        self.assertEqual(result["output"]["missing"], ["L2-999.flag"])
        self.assertEqual(result["upstream_insufficient"], [])

    def test_insufficient_root_not_read_by_column_is_not_listed(self):
        contract = _contract("L2-102", [_read("L1-001.value", True)], "Keyword: {{L1-001.value}}")
        context = {"L1-001": {"value": "kw alpha"}, "L2-101": _insufficient_upstream()}
        model = RecordingModel(_ok_reply())
        result = run_column(contract, context, model)
        self.assertTrue(result["called_model"])
        self.assertEqual(result["upstream_insufficient"], [])


# ---------------------------------------------------------------------------
# run_stage chains
# ---------------------------------------------------------------------------

class ChainTests(unittest.TestCase):

    def _contracts(self, b_reads_a_required):
        a = _contract("L2-101", [_read("L1-001.value", True, "keyword")], "Keyword: {{L1-001.value}}")
        b = _contract(
            "L2-102",
            [_read("L2-101.flag", b_reads_a_required, "flag from the first column"),
             _read("L1-002.value", True, "market")],
            "Flag: {{L2-101.flag}}\nMarket: {{L1-002.value}}",
        )
        c = _contract("L2-103", [_read("L2-102.value", True, "text from the second column")],
                      "Upstream: {{L2-102.value}}")
        return [a, b, c]

    def test_optional_read_of_insufficient_first_column_does_not_reach_third(self):
        model = RecordingModel(_ok_reply(value="b result"))
        context = {"L1-001": {"value": ""}, "L1-002": {"value": "de-DE"}}
        results = run_stage(self._contracts(False), context, model)
        self.assertEqual([r["called_model"] for r in results], [False, True, True])
        self.assertEqual(model.users, ["Flag: (not provided)\nMarket: de-DE", "Upstream: b result"])
        self.assertEqual(results[0]["output"]["status"], INSUFFICIENT)
        self.assertEqual(results[1]["upstream_insufficient"], ["L2-101"])
        self.assertEqual(results[2]["upstream_insufficient"], [])
        self.assertEqual(results[2]["output"]["status"], "OK")
        self.assertTrue(all(r["passed"] for r in results))

    def test_required_read_of_insufficient_first_column_stops_second_and_third(self):
        model = RecordingModel(_ok_reply(value="b result"))
        context = {"L1-001": {"value": ""}, "L1-002": {"value": "de-DE"}}
        results = run_stage(self._contracts(True), context, model)
        self.assertEqual([r["called_model"] for r in results], [False, False, False])
        self.assertEqual(model.users, [])
        self.assertEqual(results[1]["output"]["status"], INSUFFICIENT)
        self.assertEqual(results[1]["output"]["missing"], ["L2-101.flag"])
        self.assertEqual(results[2]["output"]["status"], INSUFFICIENT)
        self.assertEqual(results[2]["output"]["missing"], ["L2-102.value"])
        self.assertEqual(results[2]["upstream_insufficient"], ["L2-102"])


# ---------------------------------------------------------------------------
# Validator: N1 note
# ---------------------------------------------------------------------------

def _string_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["status", "missing", "value"],
        "properties": {
            "status": {"type": "string", "enum": ["OK", INSUFFICIENT]},
            "missing": {"type": "array", "items": {"type": "string"}},
            "value": {"type": "string"},
        },
    }


def _vc_column(field_id, field_name, reads, prompt):
    return {
        "field_id": field_id,
        "field_name": field_name,
        "purpose": "Test column.",
        "reads": reads,
        "output_schema": _string_schema(),
        "on_missing_input": "Return INSUFFICIENT_INPUT.",
        "system_instruction": {
            "role": "You process one test input.",
            "rules": ["Use only the given inputs."],
            "output_rule": "Return one JSON object matching output_schema and nothing else.",
        },
        "dynamic_prompt": prompt,
    }


def _spec_columns():
    return [
        {"field_id": "L1-001", "field_name": "keyword", "depends_on": [], "output_contract": {"output_type": "string"}},
        {"field_id": "L1-002", "field_name": "market", "depends_on": [], "output_contract": {"output_type": "string"}},
        {"field_id": "L2-101", "field_name": "intent_check", "depends_on": ["L1-001", "L1-002"],
         "output_contract": {"output_type": "string"}},
    ]


def _contracts_by_stage(l2_reads):
    prompt = "Keyword: {{L1-001.value}}\nMarket: {{L1-002.value}}"
    l1 = [
        _vc_column("L1-001", "keyword", [], "Give the keyword."),
        _vc_column("L1-002", "market", [], "Give the market."),
    ]
    l2 = [_vc_column("L2-101", "intent_check", copy.deepcopy(l2_reads), prompt)]
    return {
        "L1": {"stage": "L1", "contract_version": "1.0", "columns": l1},
        "L2": {"stage": "L2", "contract_version": "1.0", "columns": l2},
    }


CLEAN_READS = [_read("L1-001.value", True, "keyword"), _read("L1-002.value", True, "market")]
OPTIONAL_UPSTREAM_READS = [_read("L1-001.value", True, "keyword"), _read("L1-002.value", False, "market")]


def _n1(result):
    return [note for note in result["notes"] if note["rule"] == "N1"]


class N1ValidatorTests(unittest.TestCase):

    def test_clean_contract_has_no_n1_note(self):
        result = vc.check_all(_spec_columns(), _contracts_by_stage(CLEAN_READS), set())
        self.assertEqual(_n1(result), [])
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["summary"]["failed"], 0)

    def test_optional_only_upstream_read_gets_n1_note(self):
        result = vc.check_all(_spec_columns(), _contracts_by_stage(OPTIONAL_UPSTREAM_READS), set())
        notes = _n1(result)
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["stage"], "L2")
        self.assertEqual(notes[0]["field_id"], "L2-101")
        self.assertIn("L1-002.value", notes[0]["message"])
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["summary"]["failed"], 0)

    def test_n1_does_not_change_failure_counts(self):
        with_n1 = _contracts_by_stage(OPTIONAL_UPSTREAM_READS)
        clean = _contracts_by_stage(CLEAN_READS)
        for stage_file in (with_n1, clean):
            stage_file["L2"]["columns"][0]["reads"][0]["why"] = ""   # a real R9 failure in both
        a = vc.check_all(_spec_columns(), with_n1, set())
        b = vc.check_all(_spec_columns(), clean, set())
        self.assertEqual(a["summary"], b["summary"])
        self.assertEqual(a["failures"], b["failures"])
        self.assertEqual(a["summary"]["failed"], 1)
        self.assertEqual(len(_n1(a)), 1)
        self.assertEqual(_n1(b), [])

    def test_cli_exit_code_unchanged_and_n1_listed_in_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = os.path.join(tmp, "spec.json")
            brief_path = os.path.join(tmp, "BRIEF_FIELDS.md")
            contracts_dir = os.path.join(tmp, "contracts")
            os.makedirs(contracts_dir)
            with open(spec_path, "w", encoding="utf-8") as handle:
                json.dump({"columns": _spec_columns()}, handle)
            with open(brief_path, "w", encoding="utf-8") as handle:
                handle.write("")
            for stage, data in _contracts_by_stage(OPTIONAL_UPSTREAM_READS).items():
                with open(os.path.join(contracts_dir, stage + ".json"), "w", encoding="utf-8") as handle:
                    json.dump(data, handle)
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = vc.main(["--spec", spec_path, "--contracts", contracts_dir,
                                "--brief", brief_path, "--json"])
            payload = json.loads(buffer.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(payload["failures"], [])
        self.assertEqual([note["rule"] for note in payload["notes"]], ["N1"])


if __name__ == "__main__":
    unittest.main()
