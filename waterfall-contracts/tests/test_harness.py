"""Unit tests for the column harness. Run from the workspace root:

    python -m unittest tests.test_harness
"""
import contextlib
import io
import json
import os
import tempfile
import unittest

from harness.prompt import NOT_PROVIDED, build, is_empty, resolve
from harness.runner import main, run_column, run_stage
from harness.schema import validate
from harness.trace import leaked_values, untraceable_numbers


def _raising_model(system, user):
    raise AssertionError("model must not be called")


def _text_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["status", "missing", "value"],
        "properties": {
            "status": {"type": "string", "enum": ["OK", "INSUFFICIENT_INPUT"]},
            "missing": {"type": "array", "items": {"type": "string"}},
            "value": {"type": "string"},
        },
    }


def _contract(field_id="L2-101", reads=None, prompt="Keyword: {{L1-001.value}}", schema=None):
    if reads is None:
        reads = [{"ref": "L1-001.value", "required": True, "why": "the keyword"}]
    return {
        "field_id": field_id,
        "field_name": "test_column",
        "purpose": "Test column.",
        "reads": reads,
        "output_schema": schema or _text_schema(),
        "on_missing_input": "Return INSUFFICIENT_INPUT.",
        "system_instruction": {
            "role": "You process one keyword.",
            "rules": ["Use only the given keyword.", "Do not guess."],
            "output_rule": "Return one JSON object matching output_schema and nothing else.",
        },
        "dynamic_prompt": prompt,
    }


class SchemaTests(unittest.TestCase):
    def test_valid_instance_has_no_errors(self):
        schema = {"type": "object", "required": ["a"], "properties": {"a": {"type": "integer"}}}
        self.assertEqual(validate({"a": 1}, schema), [])

    def test_type_keyword_each_type(self):
        self.assertEqual(validate("x", {"type": "string"}), [])
        self.assertEqual(validate(3, {"type": "integer"}), [])
        self.assertEqual(validate(2.5, {"type": "number"}), [])
        self.assertEqual(validate(True, {"type": "boolean"}), [])
        self.assertEqual(validate(None, {"type": "null"}), [])
        self.assertEqual(validate({}, {"type": "object"}), [])
        self.assertEqual(validate([], {"type": "array"}), [])
        self.assertEqual(len(validate("x", {"type": "integer"})), 1)
        self.assertEqual(len(validate([], {"type": "object"})), 1)

    def test_type_list(self):
        schema = {"type": ["string", "null"]}
        self.assertEqual(validate(None, schema), [])
        self.assertEqual(validate("s", schema), [])
        self.assertEqual(len(validate(1, schema)), 1)

    def test_bool_is_not_a_number_or_integer(self):
        self.assertEqual(len(validate(True, {"type": "integer"})), 1)
        self.assertEqual(len(validate(False, {"type": "number"})), 1)
        self.assertEqual(len(validate(1, {"type": "boolean"})), 1)
        self.assertEqual(validate(1, {"type": "integer"}), [])

    def test_integer_rejects_fraction_but_accepts_whole_float(self):
        self.assertEqual(len(validate(2.5, {"type": "integer"})), 1)
        self.assertEqual(validate(2.0, {"type": "integer"}), [])

    def test_required_and_properties(self):
        schema = {
            "type": "object",
            "required": ["name", "age"],
            "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
        }
        errors = validate({"name": 5}, schema)
        self.assertTrue(any("missing required property 'age'" in e for e in errors))
        self.assertTrue(any("$.name" in e for e in errors))

    def test_additional_properties_false_at_top_and_nested_levels(self):
        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "a": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {"b": {"type": "integer"}},
                }
            },
        }
        self.assertEqual(validate({"a": {"b": 1}}, schema), [])
        errors = validate({"a": {"b": 1, "c": 2}}, schema)
        self.assertEqual(len(errors), 1)
        self.assertIn("$.a", errors[0])
        self.assertIn("'c'", errors[0])
        self.assertEqual(len(validate({"z": 1}, schema)), 1)

    def test_additional_properties_as_schema(self):
        schema = {"type": "object", "additionalProperties": {"type": "integer"}}
        self.assertEqual(validate({"x": 1}, schema), [])
        self.assertEqual(len(validate({"x": "no"}, schema)), 1)

    def test_items_reports_element_path(self):
        schema = {"type": "array", "items": {"type": "string"}}
        self.assertEqual(validate(["a", "b"], schema), [])
        errors = validate(["a", 2], schema)
        self.assertEqual(len(errors), 1)
        self.assertIn("$[1]", errors[0])

    def test_enum_is_bool_safe(self):
        self.assertEqual(validate("OK", {"enum": ["OK", "INSUFFICIENT_INPUT"]}), [])
        self.assertEqual(len(validate("NO", {"enum": ["OK"]})), 1)
        self.assertEqual(len(validate(True, {"enum": [1]})), 1)
        self.assertEqual(validate(1, {"enum": [1, 2]}), [])

    def test_min_max_items(self):
        schema = {"type": "array", "minItems": 1, "maxItems": 2}
        self.assertEqual(len(validate([], schema)), 1)
        self.assertEqual(validate([1], schema), [])
        self.assertEqual(len(validate([1, 2, 3], schema)), 1)

    def test_min_max_length(self):
        schema = {"type": "string", "minLength": 2, "maxLength": 4}
        self.assertEqual(len(validate("a", schema)), 1)
        self.assertEqual(validate("abcd", schema), [])
        self.assertEqual(len(validate("abcde", schema)), 1)

    def test_minimum_maximum_ignore_bool(self):
        schema = {"type": "number", "minimum": 0, "maximum": 10}
        self.assertEqual(len(validate(-1, schema)), 1)
        self.assertEqual(len(validate(11, schema)), 1)
        self.assertEqual(validate(10, schema), [])
        self.assertEqual(len(validate(True, {"minimum": 0}) + validate(True, {"type": "integer"})), 1)


class ResolveAndEmptyTests(unittest.TestCase):
    def test_resolve_flat_and_nested(self):
        context = {"L1-905": {"a": {"b": "deep"}, "top": 3}}
        self.assertEqual(resolve("L1-905.top", context), (True, 3))
        self.assertEqual(resolve("L1-905.a.b", context), (True, "deep"))

    def test_resolve_missing_paths(self):
        context = {"L1-905": {"a": "text"}}
        self.assertEqual(resolve("L1-905.zzz", context), (False, None))
        self.assertEqual(resolve("L1-905.a.b", context), (False, None))
        self.assertEqual(resolve("L1-999.a", context), (False, None))

    def test_resolve_returns_found_none_value(self):
        self.assertEqual(resolve("L1-001.value", {"L1-001": {"value": None}}), (True, None))

    def test_is_empty(self):
        self.assertTrue(is_empty(None))
        self.assertTrue(is_empty(""))
        self.assertTrue(is_empty([]))
        self.assertTrue(is_empty({}))
        self.assertFalse(is_empty(0))
        self.assertFalse(is_empty(False))
        self.assertFalse(is_empty("x"))
        self.assertFalse(is_empty([0]))


class BuildTests(unittest.TestCase):
    def test_substitutes_read_fields_with_strings_and_json(self):
        contract = _contract(
            reads=[
                {"ref": "L1-001.value", "required": True, "why": "k"},
                {"ref": "research_brief.counts", "required": False, "why": "c"},
            ],
            prompt="Keyword: {{L1-001.value}}\nCounts: {{research_brief.counts}}",
        )
        context = {"L1-001": {"value": "alpha beta"}, "research_brief": {"counts": {"x": 1, "y": True}}}
        built = build(contract, context)
        self.assertEqual(built["user"], 'Keyword: alpha beta\nCounts: {"x":1,"y":true}')
        self.assertEqual(built["missing_required"], [])
        self.assertEqual(built["used_refs"], ["L1-001.value", "research_brief.counts"])

    def test_stray_token_raises(self):
        contract = _contract(prompt="A {{L1-001.value}} B {{L1-999.secret}}")
        context = {"L1-001": {"value": "x"}, "L1-999": {"secret": "hidden"}}
        with self.assertRaises(ValueError):
            build(contract, context)

    def test_unread_value_never_appears_in_prompt(self):
        contract = _contract(prompt="Keyword: {{L1-001.value}}")
        context = {"L1-001": {"value": "alpha"}, "L1-002": {"other": "must not show up"}}
        built = build(contract, context)
        self.assertNotIn("must not show up", built["user"])

    def test_optional_missing_renders_not_provided(self):
        reads = [
            {"ref": "L1-001.value", "required": True, "why": "k"},
            {"ref": "L1-905.vertical", "required": False, "why": "v"},
            {"ref": "L1-906.tags", "required": False, "why": "t"},
        ]
        contract = _contract(
            reads=reads,
            prompt="K={{L1-001.value}} V={{L1-905.vertical}} T={{L1-906.tags}}",
        )
        context = {"L1-001": {"value": "kw"}, "L1-906": {"tags": []}}
        built = build(contract, context)
        self.assertEqual(built["user"], f"K=kw V={NOT_PROVIDED} T={NOT_PROVIDED}")
        self.assertEqual(built["missing_required"], [])
        self.assertEqual(built["used_refs"], ["L1-001.value"])

    def test_required_missing_is_reported(self):
        contract = _contract(prompt="K={{L1-001.value}}")
        built = build(contract, {"L1-001": {"value": ""}})
        self.assertEqual(built["missing_required"], ["L1-001.value"])
        self.assertEqual(built["user"], f"K={NOT_PROVIDED}")

    def test_system_has_role_numbered_rules_output_rule_and_schema(self):
        contract = _contract()
        built = build(contract, {"L1-001": {"value": "kw"}})
        system = built["system"]
        self.assertIn("You process one keyword.", system)
        self.assertIn("1. Use only the given keyword.", system)
        self.assertIn("2. Do not guess.", system)
        self.assertIn("Return one JSON object matching output_schema", system)
        self.assertIn(json.dumps(_text_schema(), separators=(",", ":")), system)
        self.assertNotIn("{{", system)

    def test_system_token_is_rejected(self):
        contract = _contract()
        contract["system_instruction"]["rules"] = ["Use {{L1-001.value}}"]
        with self.assertRaises(ValueError):
            build(contract, {"L1-001": {"value": "kw"}})


class TraceTests(unittest.TestCase):
    def test_leak_detected_for_unread_upstream_string(self):
        context = {
            "L1-001": {"value": "apple juice"},
            "L1-002": {"summary": "This upstream sentence was never requested"},
        }
        reads = [{"ref": "L1-001.value", "required": True, "why": "k"}]
        prompt = "Keyword: apple juice\nNotes: This upstream sentence was never requested"
        self.assertEqual(
            leaked_values(prompt, context, reads),
            ["This upstream sentence was never requested"],
        )

    def test_clean_prompt_passes(self):
        context = {
            "L1-001": {"value": "apple juice"},
            "L1-002": {"summary": "This upstream sentence was never requested"},
        }
        reads = [{"ref": "L1-001.value", "required": True, "why": "k"}]
        self.assertEqual(leaked_values("Keyword: apple juice", context, reads), [])

    def test_read_string_is_not_a_leak(self):
        context = {"L1-001": {"value": "a long keyword phrase"}}
        reads = ["L1-001.value"]
        self.assertEqual(leaked_values("Keyword: a long keyword phrase", context, reads), [])

    def test_short_strings_are_ignored(self):
        context = {"L1-002": {"s": "short"}}
        self.assertEqual(leaked_values("contains short here", context, []), [])

    def test_untraceable_numbers_reported(self):
        output = {"status": "OK", "missing": [], "value": "Volume 1250 and rank 7, 42 results"}
        inputs = "Keyword 42 with volume 1,250"
        self.assertEqual(untraceable_numbers(output, inputs), [])
        output2 = {"status": "OK", "missing": [], "value": "Volume 9876 and rank 33"}
        self.assertEqual(untraceable_numbers(output2, inputs), ["9876", "33"])

    def test_untraceable_numeric_leaves_and_keys(self):
        inputs = "nothing numeric here"
        self.assertEqual(untraceable_numbers({"score": 87}, inputs), ["87"])
        self.assertEqual(untraceable_numbers({"10": "ok"}, inputs), [])
        self.assertEqual(untraceable_numbers({"n": True}, inputs), [])
        self.assertEqual(untraceable_numbers({"n": -54}, "54 is here"), [])

    def test_single_digit_numbers_are_ignored(self):
        self.assertEqual(untraceable_numbers({"v": "3 items"}, "none"), [])

    def test_digit_inside_longer_number_does_not_satisfy_match(self):
        self.assertEqual(untraceable_numbers({"v": "120"}, "the value is 1200"), ["120"])


class RunnerTests(unittest.TestCase):
    def test_fenced_json_is_parsed(self):
        contract = _contract()
        payload = {"status": "OK", "missing": [], "value": "alpha"}
        for wrapped in (
            "```json\n" + json.dumps(payload) + "\n```",
            "```\n" + json.dumps(payload) + "\n```",
            json.dumps(payload),
        ):
            result = run_column(contract, {"L1-001": {"value": "alpha"}}, lambda s, u, w=wrapped: w)
            self.assertTrue(result["called_model"])
            self.assertEqual(result["output"], payload)
            self.assertEqual(result["schema_errors"], [])
            self.assertTrue(result["passed"])

    def test_invalid_json_is_schema_error(self):
        result = run_column(_contract(), {"L1-001": {"value": "alpha"}}, lambda s, u: "not json")
        self.assertEqual(len(result["schema_errors"]), 1)
        self.assertTrue(result["schema_errors"][0].startswith("invalid JSON:"))
        self.assertFalse(result["passed"])

    def test_schema_violation_fails(self):
        bad = json.dumps({"status": "MAYBE", "missing": [], "value": "x"})
        result = run_column(_contract(), {"L1-001": {"value": "alpha"}}, lambda s, u: bad)
        self.assertTrue(result["schema_errors"])
        self.assertFalse(result["passed"])

    def test_required_missing_does_not_call_model_and_validates(self):
        result = run_column(_contract(), {"L1-001": {"value": ""}}, _raising_model)
        self.assertFalse(result["called_model"])
        self.assertEqual(result["output"]["status"], "INSUFFICIENT_INPUT")
        self.assertEqual(result["output"]["missing"], ["L1-001.value"])
        self.assertEqual(result["output"]["value"], "")
        self.assertEqual(result["schema_errors"], [])
        self.assertEqual(result["untraceable_numbers"], [])
        self.assertTrue(result["passed"])

    def test_insufficient_object_fills_nested_required_objects(self):
        schema = {
            "type": "object",
            "additionalProperties": False,
            "required": ["status", "missing", "stats", "tags", "count", "flag", "maybe"],
            "properties": {
                "status": {"type": "string", "enum": ["OK", "INSUFFICIENT_INPUT"]},
                "missing": {"type": "array", "items": {"type": "string"}},
                "stats": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["inner"],
                    "properties": {
                        "inner": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["n"],
                            "properties": {"n": {"type": "integer"}},
                        }
                    },
                },
                "tags": {"type": "array", "items": {"type": "string"}},
                "count": {"type": "integer"},
                "flag": {"type": "boolean"},
                "maybe": {"type": ["string", "null"]},
            },
        }
        result = run_column(_contract(schema=schema), {"L1-001": {"value": ""}}, _raising_model)
        output = result["output"]
        self.assertEqual(output["stats"], {"inner": {"n": 0}})
        self.assertEqual(output["tags"], [])
        self.assertEqual(output["count"], 0)
        self.assertIs(output["flag"], False)
        self.assertIsNone(output["maybe"])      # nullable fields are empty as null
        self.assertEqual(result["schema_errors"], [])

    def test_leak_in_literal_prompt_text_fails_column(self):
        contract = _contract(
            prompt="Keyword: {{L1-001.value}}\nNote: This upstream sentence was never requested"
        )
        context = {
            "L1-001": {"value": "apple juice"},
            "L1-002": {"summary": "This upstream sentence was never requested"},
        }
        ok = json.dumps({"status": "OK", "missing": [], "value": "fine"})
        result = run_column(contract, context, lambda s, u: ok)
        self.assertEqual(result["leaks"], ["This upstream sentence was never requested"])
        self.assertFalse(result["passed"])

    def test_untraceable_number_in_output_fails_column(self):
        out = json.dumps({"status": "OK", "missing": [], "value": "volume 8765"})
        result = run_column(_contract(), {"L1-001": {"value": "alpha"}}, lambda s, u: out)
        self.assertEqual(result["untraceable_numbers"], ["8765"])
        self.assertFalse(result["passed"])

    def test_traceable_number_passes(self):
        out = json.dumps({"status": "OK", "missing": [], "value": "volume 4200"})
        result = run_column(_contract(), {"L1-001": {"value": "volume 4200"}}, lambda s, u: out)
        self.assertEqual(result["untraceable_numbers"], [])
        self.assertTrue(result["passed"])

    def test_run_stage_chains_two_columns(self):
        first = _contract(
            field_id="L2-101",
            reads=[{"ref": "L1-001.value", "required": True, "why": "k"}],
            prompt="Keyword: {{L1-001.value}}",
        )
        second = _contract(
            field_id="L2-102",
            reads=[{"ref": "L2-101.value", "required": True, "why": "upstream"}],
            prompt="Upstream: {{L2-101.value}}",
        )
        seen = []

        def model(system, user):
            seen.append(user)
            if user.startswith("Keyword:"):
                return json.dumps({"status": "OK", "missing": [], "value": "classified alpha"})
            return json.dumps({"status": "OK", "missing": [], "value": "final beta"})

        context = {"L1-001": {"value": "alpha"}}
        results = run_stage([first, second], context, model)
        self.assertEqual([r["field_id"] for r in results], ["L2-101", "L2-102"])
        self.assertEqual(seen[1], "Upstream: classified alpha")
        self.assertEqual(results[1]["output"]["value"], "final beta")
        self.assertTrue(all(r["passed"] for r in results))
        self.assertNotIn("L2-101", context)

    def test_run_stage_missing_upstream_makes_downstream_insufficient(self):
        first = _contract(
            field_id="L2-101",
            reads=[{"ref": "L1-001.value", "required": True, "why": "k"}],
            prompt="Keyword: {{L1-001.value}}",
        )
        second = _contract(
            field_id="L2-102",
            reads=[{"ref": "L2-101.value", "required": True, "why": "upstream"}],
            prompt="Upstream: {{L2-101.value}}",
        )
        calls = []

        def model(system, user):
            calls.append(user)
            return "not json"

        results = run_stage([first, second], {"L1-001": {"value": ""}}, model)
        self.assertFalse(results[0]["called_model"])
        self.assertFalse(results[1]["called_model"])
        self.assertEqual(results[1]["output"]["missing"], ["L2-101.value"])
        self.assertEqual(calls, [])

    def test_cli_echo_prints_one_line_per_column(self):
        columns = [_contract(field_id="L2-101"), _contract(field_id="L2-102")]
        with tempfile.TemporaryDirectory() as tmp:
            contracts_path = os.path.join(tmp, "stage.json")
            case_path = os.path.join(tmp, "case.json")
            with open(contracts_path, "w", encoding="utf-8") as handle:
                json.dump({"stage": "L2", "contract_version": "1.0", "columns": columns}, handle)
            with open(case_path, "w", encoding="utf-8") as handle:
                json.dump({"user_input": {}, "research_brief": {}, "L1-001": {"value": "kw"}}, handle)
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = main(["--contracts", contracts_path, "--case", case_path, "--echo"])
        lines = [line for line in buffer.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        first = json.loads(lines[0])
        self.assertEqual(first["field_id"], "L2-101")
        self.assertTrue(first["called_model"])
        self.assertEqual(first["output"]["status"], "OK")
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
