"""Malformed-input hardening tests for apply_contracts_to_spec.py and make_case.py (TASK-210).

Run from waterfall-contracts/:
    python -m unittest tests.test_apply_and_make_case_hardening -v
    python -m unittest discover -s tests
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
from unittest import mock

sys.dont_write_bytecode = True

WORKSPACE = Path(__file__).resolve().parent.parent


def _load_script(name: str):
    script = WORKSPACE / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, script)
    mod = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


ac = _load_script("apply_contracts_to_spec")
mc = _load_script("make_case")


def _valid_contract_doc():
    return {
        "stage": "L1",
        "contract_version": "1.0",
        "columns": [
            {
                "field_id": "L1-000",
                "field_name": "base",
                "purpose": "Parse brief.",
                "reads": [{"ref": "user_input.raw_brief", "required": True, "why": "test"}],
                "output_schema": {"type": "object", "properties": {"status": {"type": "string"}}},
                "on_missing_input": "Return INSUFFICIENT_INPUT.",
                "system_instruction": {
                    "role": "Analyst",
                    "rules": ["Rule 1"],
                    "output_rule": "Return JSON.",
                },
                "dynamic_prompt": "Brief: {{user_input.raw_brief}}",
            }
        ],
    }


def _valid_spec():
    return {
        "spec_version": "test",
        "columns": [
            {
                "field_id": "L1-000",
                "field_name": "base",
                "depends_on": [],
                "output_contract": {"output_type": "string"},
            }
        ],
    }


class TestApplyContractsHardening(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.contracts_dir = self.root / "contracts"
        self.contracts_dir.mkdir()
        self.spec_path = self.root / "spec.json"
        self.out_path = self.root / "out.json"
        self.spec_path.write_text(json.dumps(_valid_spec()), encoding="utf-8")
        (self.contracts_dir / "L1.json").write_text(json.dumps(_valid_contract_doc()), encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_cli(self, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ac.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_load_contracts_rejects_corrupt_nonfinite_nondict_and_bad_paths(self) -> None:
        for bad_dir in ("", "   ", "bad\x00dir"):
            with self.assertRaises(ValueError):
                ac.load_contracts(bad_dir)

        for payload in ("{not valid json", '{"contract_version": "1.0", "score": NaN}', '["not", "a", "dict"]'):
            bad_dir = self.root / f"c_{abs(hash(payload))}"
            bad_dir.mkdir()
            (bad_dir / "L1.json").write_text(payload, encoding="utf-8")
            with self.assertRaises(ValueError):
                ac.load_contracts(str(bad_dir))

    def test_apply_rejects_malformed_structures_with_value_error(self) -> None:
        with self.assertRaises(ValueError):
            ac.apply(["not-a-dict"], {"L1": _valid_contract_doc()})  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            ac.apply(_valid_spec(), ["not-a-mapping"])  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            ac.apply(_valid_spec(), {"L1": ["not-a-dict"]})

        with self.assertRaises(ValueError):
            ac.apply(_valid_spec(), {"L1": {"contract_version": "1.0", "columns": "not-a-list"}})

        with self.assertRaises(ValueError):
            ac.apply({"columns": ["not-a-dict"]}, {"L1": _valid_contract_doc()})

        bad_oc_spec = _valid_spec()
        bad_oc_spec["columns"][0]["output_contract"] = "not-a-dict"
        with self.assertRaises(ValueError):
            ac.apply(bad_oc_spec, {"L1": _valid_contract_doc()})

        bad_reads = _valid_contract_doc()
        bad_reads["columns"][0]["reads"] = ["not-a-dict"]
        with self.assertRaises(ValueError):
            ac.apply(_valid_spec(), {"L1": bad_reads})

        bad_si = _valid_contract_doc()
        bad_si["columns"][0]["system_instruction"] = "not-a-dict"
        with self.assertRaises(ValueError):
            ac.apply(_valid_spec(), {"L1": bad_si})

        bad_schema = _valid_contract_doc()
        bad_schema["columns"][0]["output_schema"] = ["not-a-dict"]
        with self.assertRaises(ValueError):
            ac.apply(_valid_spec(), {"L1": bad_schema})

    def test_cli_rejects_null_byte_blank_dir_and_nonfinite_inputs_cleanly(self) -> None:
        for argv in (
            ("bad\x00spec.json", str(self.contracts_dir), str(self.out_path)),
            (str(self.spec_path), "bad\x00dir", str(self.out_path)),
            (str(self.spec_path), str(self.contracts_dir), "bad\x00out.json"),
            ("   ", str(self.contracts_dir), str(self.out_path)),
            (str(self.spec_path), str(self.contracts_dir), str(self.contracts_dir)),
        ):
            code, _out, err = self._run_cli(*argv)
            self.assertEqual(code, 1, f"Expected exit 1 for {argv!r}, got {code}: {err}")
            self.assertIn("error:", err)

        nan_spec = self.root / "nan_spec.json"
        nan_spec.write_text('{"columns": [], "bad": NaN}', encoding="utf-8")
        code, _out, err = self._run_cli(str(nan_spec), str(self.contracts_dir), str(self.out_path))
        self.assertEqual(code, 1)
        self.assertIn("non-finite", err.lower())
        self.assertFalse(self.out_path.exists())

    def test_cli_enforces_allow_nan_false_when_writing_output(self) -> None:
        poisoned_out = {"columns": [], "bad": float("nan"), "contracts_applied": {}}
        with mock.patch.object(ac, "apply", return_value=(poisoned_out, [])):
            code, _out, err = self._run_cli(str(self.spec_path), str(self.contracts_dir), str(self.out_path))
        self.assertEqual(code, 1)
        self.assertIn("error:", err)
        self.assertFalse(self.out_path.exists())


class TestMakeCaseHardening(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.cases = self.root / "cases"
        self.cases.mkdir()
        self.user_input = self.root / "user_input.json"
        self.brief = self.root / "brief.json"
        self.schema = self.root / "brief.schema.json"
        self.out = self.cases / "case.json"

        self.user_input.write_text(
            json.dumps({"raw_brief": "Real brief text.", "first_party_evidence": []}),
            encoding="utf-8",
        )
        self.brief.write_text(
            json.dumps(
                {
                    "keyword": "commercial lease review",
                    "own_domain": "example.com",
                    "data_completeness": {"serp": True},
                    "missing_data": [],
                }
            ),
            encoding="utf-8",
        )
        self.schema.write_text(
            json.dumps(
                {
                    "type": "object",
                    "required": ["keyword", "own_domain", "data_completeness", "missing_data"],
                    "properties": {
                        "keyword": {"type": "string"},
                        "own_domain": {"type": "string"},
                        "data_completeness": {"type": "object"},
                        "missing_data": {"type": "array"},
                    },
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_cli(self, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = mc.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def _build_argv(self, **overrides: str):
        opts = {
            "--user-input": str(self.user_input),
            "--brief": str(self.brief),
            "--brief-schema": str(self.schema),
            "--out": str(self.out),
        }
        opts.update(overrides)
        argv = []
        for k, v in opts.items():
            argv.extend([k, v])
        return argv

    def test_parse_json_bytes_rejects_nonfinite_corrupt_and_recursion_error(self) -> None:
        for raw in (
            b'{"score": NaN}',
            b'{"score": Infinity}',
            b'{"score": -Infinity}',
            b"{corrupt",
            b"\xff\xfe",
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(mc.CaseError):
                    mc.parse_json_bytes(raw, "test payload")

        with mock.patch.object(mc.json, "loads", side_effect=RecursionError("maximum recursion depth exceeded")):
            with self.assertRaises(mc.CaseError):
                mc.parse_json_bytes(b"{}", "deep payload")

    def test_run_build_enforces_allow_nan_false(self) -> None:
        poisoned_case = {
            "_meta": {"label": "x", "brief_sha256": "0" * 64, "brief_schema_check": "full",
                      "data_completeness": {"serp": True}, "missing_data": []},
            "user_input": {"raw_brief": "x"},
            "research_brief": {"score": float("nan")},
        }
        with mock.patch.object(mc, "build_case", return_value=(poisoned_case, "")):
            code, _out, err = self._run_cli(*self._build_argv())
        self.assertEqual(code, 1)
        self.assertIn("make_case: refused:", err)
        self.assertFalse(self.out.exists())

    def test_build_rejects_null_byte_blank_dir_nonfinite_and_bad_schema(self) -> None:
        for bad_opt in (
            {"--user-input": "bad\x00input.json"},
            {"--brief": "bad\x00brief.json"},
            {"--brief-schema": "bad\x00schema.json"},
            {"--out": "bad\x00out.json"},
            {"--out": "   "},
            {"--out": str(self.cases)},
        ):
            code, _out, err = self._run_cli(*self._build_argv(**bad_opt), "--force")
            self.assertEqual(code, 1, f"Expected exit 1 for {bad_opt!r}, got {code}: {err}")
            self.assertIn("make_case: refused:", err)

        # Brief containing NaN must be refused cleanly
        self.brief.write_text(
            '{"keyword":"test","own_domain":"example.com","score":NaN,"data_completeness":{"serp":true},"missing_data":[]}',
            encoding="utf-8",
        )
        code, _out, err = self._run_cli(*self._build_argv())
        self.assertEqual(code, 1)
        self.assertIn("non-finite", err.lower())
        self.assertFalse(self.out.exists())

        # Fallback schema with non-list 'required' must be refused cleanly (not iterate characters)
        self.brief.write_text(
            json.dumps(
                {
                    "keyword": "test",
                    "own_domain": "example.com",
                    "data_completeness": {"serp": True},
                    "missing_data": [],
                }
            ),
            encoding="utf-8",
        )
        self.schema.write_text(
            json.dumps({"type": "object", "anyOf": [], "required": "keyword"}),
            encoding="utf-8",
        )
        code, _out, err = self._run_cli(*self._build_argv())
        self.assertEqual(code, 1)
        self.assertIn("'required' must be a list of strings", err)

    def test_check_rejects_null_byte_paths_nonfinite_case_and_null_brief_file(self) -> None:
        for bad_target in ("", "   ", "bad\x00path"):
            code, _out, err = self._run_cli("--check", bad_target)
            self.assertEqual(code, 1)
            self.assertIn("make_case: refused:", err)

        # Case file with NaN is reported MALFORMED cleanly
        nan_case = self.cases / "nan_case.json"
        nan_case.write_text('{"user_input": {"raw_brief": "x"}, "score": NaN}', encoding="utf-8")
        code, out, _err = self._run_cli("--check", str(nan_case))
        self.assertEqual(code, 1)
        self.assertIn("MALFORMED", out)

        # find_brief + inspect_case handle embedded null byte in _meta.brief_file without crashing
        self.assertIsNone(mc.find_brief("bad\x00brief.json"))
        sha = "a" * 64
        case_obj = {
            "_meta": {
                "label": "null-path",
                "created_at": "2026-01-01T00:00:00Z",
                "brief_file": "bad\x00brief.json",
                "brief_sha256": sha,
                "synthetic": False,
                "brief_schema_check": "full",
                "data_completeness": {"serp": True},
                "missing_data": [],
            },
            "user_input": {
                "raw_brief": "Valid brief.",
                "first_party_evidence": [],
                "research_brief_path": "bad\x00brief.json",
                "research_brief_sha256": sha,
            },
            "research_brief": {
                "keyword": "valid kw",
                "data_completeness": {"serp": True},
                "missing_data": [],
            },
        }
        errors, info = mc.inspect_case(case_obj)
        self.assertEqual(errors, [])
        self.assertIn("not checked", info["sha"])


if __name__ == "__main__":
    unittest.main()
