"""Tests for harness.models, harness.judge and harness.evaluate. No network calls.

Run from the workspace root:

    python3 -m unittest tests.test_models_judge
"""
import contextlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

from harness import evaluate as ev
from harness import judge as jd
from harness import models
from harness.models import ModelError, NotConfigured, chat_model, counting, from_env

KEY = "sk-test-KEY-0123456789"
NAMES = ["EVAL_TEST_BASE_URL", "EVAL_TEST_API_KEY", "EVAL_TEST_MODEL"]
ENV = {
    "EVAL_TEST_BASE_URL": "https://api.example.test/v1/",
    "EVAL_TEST_API_KEY": KEY,
    "EVAL_TEST_MODEL": "test-model-name",
}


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


def _column(field_id, reads, prompt):
    return {
        "field_id": field_id,
        "field_name": "test_" + field_id.lower().replace("-", "_"),
        "purpose": "Echo one value for the harness test.",
        "reads": reads,
        "output_schema": _text_schema(),
        "on_missing_input": "Return INSUFFICIENT_INPUT and list the missing refs.",
        "system_instruction": {
            "role": "You echo one value.",
            "rules": ["Copy the value exactly."],
            "output_rule": "Return one JSON object matching output_schema and nothing else.",
        },
        "dynamic_prompt": prompt,
    }


def _contracts():
    first = _column(
        "T-001",
        [{"ref": "user_input.keyword", "required": True, "why": "the keyword"}],
        "Keyword: {{user_input.keyword}}",
    )
    second = _column(
        "T-002",
        [{"ref": "T-001.value", "required": True, "why": "the upstream value"}],
        "Upstream: {{T-001.value}}",
    )
    return [first, second]


CASES = [
    {"user_input": {"keyword": "Widget Alpha"}},
    {"user_input": {"keyword": ""}},
]


def _ok(value):
    return json.dumps({"status": "OK", "missing": [], "value": value})


def _writer(_system, user):
    if user.startswith("Keyword: "):
        return _ok(user[len("Keyword: "):])
    if user.startswith("Upstream: "):
        return _ok(user[len("Upstream: "):] + " costs 42")
    raise AssertionError("unexpected prompt: " + user)


PASS = {
    "scores": {"follows_rules": 5, "uses_only_inputs": 5, "completeness": 4, "usefulness": 4},
    "violations": [],
    "verdict": "pass",
}
FAIL = {
    "scores": {"follows_rules": 2, "uses_only_inputs": 1, "completeness": 3, "usefulness": 2},
    "violations": [{"rule": "Copy the value exactly.", "evidence": "costs 42"}],
    "verdict": "fail",
}


def _judge(_system, user):
    verdict = FAIL if "42" in user.split("Output to review:")[1] else PASS
    if verdict is PASS:
        return "```json\n" + json.dumps(verdict) + "\n```"
    return json.dumps(verdict)


def _fake_transport(_url, _headers, body, _timeout):
    user = body["messages"][1]["content"]
    return {"choices": [{"message": {"content": _writer(None, user)}}]}


class ModelsTests(unittest.TestCase):
    def test_request_shape_and_key_only_in_authorization_header(self):
        captured = {}

        def fake(url, headers, body, timeout):
            captured.update(url=url, headers=dict(headers), body=body, timeout=timeout)
            return {"choices": [{"message": {"content": "hello"}}]}

        with mock.patch.dict(os.environ, ENV), mock.patch.object(models, "TRANSPORT", fake):
            model = from_env("EVAL_TEST")
            reply = model("SYSTEM TEXT", "USER TEXT")

        self.assertEqual(reply, "hello")
        self.assertEqual(captured["url"], "https://api.example.test/v1/chat/completions")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer " + KEY)
        self.assertNotIn(KEY, captured["url"])
        self.assertNotIn(KEY, json.dumps(captured["body"]))
        for name, value in captured["headers"].items():
            if name != "Authorization":
                self.assertNotIn(KEY, value)
        self.assertEqual(
            captured["body"],
            {
                "model": "test-model-name",
                "messages": [
                    {"role": "system", "content": "SYSTEM TEXT"},
                    {"role": "user", "content": "USER TEXT"},
                ],
                "temperature": 0.0,
                "max_tokens": 4000,
            },
        )
        self.assertEqual(captured["timeout"], 120)

    def test_not_configured_names_variables_and_is_raised_at_call_time(self):
        model = chat_model("EVAL_TEST_BASE_URL", "EVAL_TEST_API_KEY", "EVAL_TEST_MODEL")
        with mock.patch.dict(os.environ, {}):
            for name in NAMES:
                os.environ.pop(name, None)
            with self.assertRaises(NotConfigured) as cm:
                model("s", "u")
            message = str(cm.exception)
            for name in NAMES:
                self.assertIn(name, message)

            os.environ["EVAL_TEST_BASE_URL"] = "https://partial.example.test"
            os.environ["EVAL_TEST_API_KEY"] = KEY
            with self.assertRaises(NotConfigured) as partial:
                model("s", "u")
        self.assertIn("EVAL_TEST_MODEL", str(partial.exception))
        self.assertNotIn("EVAL_TEST_BASE_URL", str(partial.exception))
        self.assertNotIn(KEY, str(partial.exception))
        self.assertNotIn("partial.example.test", str(partial.exception))

    def test_exceptions_never_contain_the_key(self):
        def leaky(_url, headers, _body, _timeout):
            raise RuntimeError("endpoint echoed " + KEY + " and " + headers["Authorization"])

        with mock.patch.dict(os.environ, ENV), mock.patch.object(models, "TRANSPORT", leaky):
            model = from_env("EVAL_TEST")
            with self.assertRaises(ModelError) as cm:
                model("s", "u")
        self.assertNotIn(KEY, str(cm.exception))
        self.assertIn("[REDACTED]", str(cm.exception))
        self.assertIsNone(cm.exception.__context__)

    def test_default_transport_errors_are_redacted_and_request_is_built_correctly(self):
        seen = {}

        def refused(request, timeout=None):
            seen["request"] = request
            raise urllib.error.URLError("refused, echoing " + KEY)

        with mock.patch.dict(os.environ, ENV), mock.patch("urllib.request.urlopen", side_effect=refused):
            model = chat_model("EVAL_TEST_BASE_URL", "EVAL_TEST_API_KEY", "EVAL_TEST_MODEL")
            with self.assertRaises(ModelError) as cm:
                model("s", "u")

        request = seen["request"]
        self.assertEqual(request.get_full_url(), "https://api.example.test/v1/chat/completions")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer " + KEY)
        self.assertNotIn(KEY, str(cm.exception))
        self.assertIn("[REDACTED]", str(cm.exception))

    def test_counting_records_calls_and_characters(self):
        wrapped = counting(lambda system, user: "abcd")
        wrapped("sys", "user")
        wrapped("sys", "user")
        self.assertEqual(wrapped.stats, {"calls": 2, "input_chars": 14, "output_chars": 8})


class JudgeTests(unittest.TestCase):
    def setUp(self):
        self.contract = _contracts()[0]
        self.prompt_user = "Keyword: Widget Alpha"
        self.output = {"status": "OK", "missing": [], "value": "Widget Alpha"}

    def test_happy_path_returns_parsed_verdict_and_sends_rules_and_inputs(self):
        captured = {}

        def judge_model(system, user):
            captured["system"] = system
            captured["user"] = user
            return json.dumps(PASS)

        result = jd.judge(self.contract, self.prompt_user, self.output, judge_model)
        self.assertEqual(result, PASS)
        self.assertIn("Copy the value exactly.", captured["user"])
        self.assertIn(self.prompt_user, captured["user"])
        self.assertIn(json.dumps(self.output, ensure_ascii=False, indent=2), captured["user"])
        self.assertIn(json.dumps(jd.JUDGE_SCHEMA, separators=(",", ":"), ensure_ascii=False), captured["system"])

    def test_fenced_json_is_accepted(self):
        result = jd.judge(
            self.contract, self.prompt_user, self.output,
            lambda s, u: "```json\n" + json.dumps(FAIL) + "\n```",
        )
        self.assertEqual(result, FAIL)

    def test_invalid_json_returns_error(self):
        result = jd.judge(self.contract, self.prompt_user, self.output, lambda s, u: "not json at all")
        self.assertEqual(result["verdict"], "error")
        self.assertTrue(result["errors"][0].startswith("invalid JSON"))

    def test_schema_invalid_judge_output_returns_error(self):
        bad = json.loads(json.dumps(PASS))
        bad["scores"]["usefulness"] = 9
        result = jd.judge(self.contract, self.prompt_user, self.output, lambda s, u: json.dumps(bad))
        self.assertEqual(result["verdict"], "error")
        self.assertTrue(any("maximum" in message for message in result["errors"]))


class EvaluateTests(unittest.TestCase):
    def test_chained_columns_and_summary_numbers_without_judge(self):
        report = ev.evaluate(_contracts(), CASES, _writer)

        first, second = report["cases"][0]["columns"], report["cases"][1]["columns"]
        self.assertEqual(first[0]["output"]["value"], "Widget Alpha")
        self.assertEqual(first[1]["output"]["value"], "Widget Alpha costs 42")
        self.assertEqual(first[1]["untraceable_numbers"], ["42"])
        self.assertFalse(first[1]["clean"])
        self.assertFalse(second[0]["called_model"])
        self.assertTrue(second[0]["insufficient"])
        self.assertEqual(second[1]["output"]["missing"], ["T-001.value"])

        summary = report["summary"]
        self.assertEqual(
            {k: summary["T-001"][k] for k in ("runs", "schema_pass", "clean", "insufficient", "judged")},
            {"runs": 2, "schema_pass": 2, "clean": 2, "insufficient": 1, "judged": 0},
        )
        self.assertEqual(
            {k: summary["T-002"][k] for k in ("runs", "schema_pass", "clean", "insufficient", "judged")},
            {"runs": 2, "schema_pass": 2, "clean": 1, "insufficient": 1, "judged": 0},
        )

    def test_judge_runs_only_where_model_was_called(self):
        calls = []

        def judge_model(system, user):
            calls.append(user)
            return _judge(system, user)

        report = ev.evaluate(_contracts(), CASES, _writer, judge_model)
        self.assertEqual(len(calls), 2)
        self.assertEqual(report["cases"][0]["columns"][0]["judge"]["verdict"], "pass")
        self.assertEqual(report["cases"][0]["columns"][1]["judge"]["verdict"], "fail")
        self.assertIsNone(report["cases"][1]["columns"][0]["judge"])

        first = report["summary"]["T-001"]
        self.assertEqual((first["judged"], first["judge_pass"], first["judge_error"]), (1, 1, 0))
        self.assertEqual(first["judge_mean"]["usefulness"], 4.0)
        self.assertEqual(first["judge_mean"]["follows_rules"], 5.0)
        second = report["summary"]["T-002"]
        self.assertEqual((second["judged"], second["judge_pass"]), (1, 0))
        self.assertEqual(second["judge_mean"]["usefulness"], 2.0)

    def test_judge_error_is_counted_and_never_passes(self):
        report = ev.evaluate(_contracts(), CASES[:1], _writer, lambda s, u: "garbage")
        summary = report["summary"]["T-001"]
        self.assertEqual((summary["judged"], summary["judge_pass"], summary["judge_error"]), (0, 0, 1))


class CompareTests(unittest.TestCase):
    @staticmethod
    def _stats(runs, schema, clean, judged=0, passes=0, usefulness=None):
        return {
            "runs": runs,
            "schema_pass": schema,
            "clean": clean,
            "insufficient": 0,
            "judged": judged,
            "judge_pass": passes,
            "judge_error": 0,
            "judge_mean": {"follows_rules": None, "uses_only_inputs": None,
                           "completeness": None, "usefulness": usefulness},
        }

    def test_picks_better_run_and_ties(self):
        a = {
            "F1": self._stats(2, 2, 2, 2, 2, 4.0),
            "F2": self._stats(2, 2, 2, 2, 1, 3.0),
            "F3": self._stats(2, 2, 1, 2, 2, 4.0),
            "F4": self._stats(2, 2, 2, 2, 2, 3.0),
            "F5": self._stats(2, 2, 2, 2, 2, 4.0),
        }
        b = {
            "F1": self._stats(2, 1, 2, 2, 2, 4.0),
            "F2": self._stats(2, 2, 2, 2, 1, 3.0),
            "F3": self._stats(2, 2, 2, 2, 2, 4.0),
            "F4": self._stats(2, 2, 2, 2, 2, 4.0),
            "F6": self._stats(2, 2, 2),
        }
        result = ev.compare(a, b)
        self.assertEqual(result["F1"], "a")
        self.assertEqual(result["F2"], "tie")
        self.assertEqual(result["F3"], "b")
        self.assertEqual(result["F4"], "b")
        self.assertEqual(result["F5"], "missing")
        self.assertEqual(result["F6"], "missing")


class CliAndLoaderTests(unittest.TestCase):
    def _files(self, tmp):
        contracts = os.path.join(tmp, "L1.json")
        with open(contracts, "w", encoding="utf-8") as handle:
            json.dump({"stage": "L1", "contract_version": "1.0", "columns": _contracts()}, handle)
        cases = os.path.join(tmp, "case.json")
        with open(cases, "w", encoding="utf-8") as handle:
            json.dump({"_note": "synthetic", "user_input": {"keyword": "Widget Alpha"}}, handle)
        return contracts, cases

    def test_load_cases_drops_underscore_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, cases = self._files(tmp)
            loaded = ev.load_cases([cases])
        self.assertEqual(loaded, [{"user_input": {"keyword": "Widget Alpha"}}])

    def test_cli_exits_2_naming_unset_writer_variables(self):
        with tempfile.TemporaryDirectory() as tmp:
            contracts, cases = self._files(tmp)
            err = io.StringIO()
            with mock.patch.dict(os.environ), contextlib.redirect_stderr(err):
                for name in NAMES:
                    os.environ.pop(name, None)
                code = ev.main(["--contracts", contracts, "--cases", cases, "--writer-prefix", "EVAL_TEST"])
        self.assertEqual(code, 2)
        for name in NAMES:
            self.assertIn(name, err.getvalue())

    def test_cli_exits_2_naming_unset_judge_variables(self):
        with tempfile.TemporaryDirectory() as tmp:
            contracts, cases = self._files(tmp)
            err = io.StringIO()
            with mock.patch.dict(os.environ, ENV), contextlib.redirect_stderr(err):
                for name in ("EVAL_JUDGE_BASE_URL", "EVAL_JUDGE_API_KEY", "EVAL_JUDGE_MODEL"):
                    os.environ.pop(name, None)
                code = ev.main([
                    "--contracts", contracts, "--cases", cases,
                    "--writer-prefix", "EVAL_TEST", "--judge-prefix", "EVAL_JUDGE",
                ])
        self.assertEqual(code, 2)
        self.assertIn("EVAL_JUDGE_API_KEY", err.getvalue())
        self.assertNotIn("EVAL_TEST_API_KEY", err.getvalue())

    def test_cli_runs_with_configured_writer_and_writes_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            contracts, cases = self._files(tmp)
            out = os.path.join(tmp, "report.json")
            with mock.patch.dict(os.environ, ENV), mock.patch.object(models, "TRANSPORT", _fake_transport), \
                    contextlib.redirect_stdout(io.StringIO()):
                code = ev.main(["--contracts", contracts, "--cases", cases,
                                "--writer-prefix", "EVAL_TEST", "--out", out])
            with open(out, encoding="utf-8") as handle:
                report = json.load(handle)
        self.assertEqual(code, 0)
        self.assertEqual(report["summary"]["T-001"]["runs"], 1)
        self.assertEqual(report["cases"][0]["columns"][0]["output"]["value"], "Widget Alpha")


if __name__ == "__main__":
    unittest.main()
