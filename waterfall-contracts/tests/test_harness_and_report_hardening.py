"""Offline malformed-input hardening tests for harness/{runner,evaluate}.py and scripts/contract_report.py (TASK-202).

Run from waterfall-contracts/:
    python -m unittest tests.test_harness_and_report_hardening -v
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

WORKSPACE = Path(__file__).resolve().parent.parent
if str(WORKSPACE) not in sys.path:
    sys.path.insert(0, str(WORKSPACE))

from harness import evaluate as ev  # noqa: E402
from harness import runner as rn  # noqa: E402

_cr_spec = importlib.util.spec_from_file_location(
    "contract_report_task202", WORKSPACE / "scripts" / "contract_report.py"
)
assert _cr_spec is not None and _cr_spec.loader is not None
cr = importlib.util.module_from_spec(_cr_spec)
_cr_spec.loader.exec_module(cr)


def _minimal_contract(field_id: str = "L1-001") -> dict:
    return {
        "field_id": field_id,
        "field_name": "sample",
        "reads": [{"ref": "user_input.keyword", "required": True, "why": "kw"}],
        "output_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["status", "missing", "score"],
            "properties": {
                "status": {"type": "string", "enum": ["OK", "INSUFFICIENT_INPUT"]},
                "missing": {"type": "array", "items": {"type": "string"}},
                "score": {"type": ["number", "null"]},
            },
        },
        "system_instruction": {"role": "r", "rules": [], "output_rule": "json"},
        "dynamic_prompt": "Keyword: {{user_input.keyword}}",
    }


class RunnerHardeningTests(unittest.TestCase):
    def test_run_column_rejects_non_finite_json_constants(self) -> None:
        contract = _minimal_contract()
        context = {"user_input": {"keyword": "seo"}}
        for bad_payload in (
            '{"status": "OK", "missing": [], "score": NaN}',
            '{"status": "OK", "missing": [], "score": Infinity}',
            '{"status": "OK", "missing": [], "score": -Infinity}',
        ):
            res = rn.run_column(contract, context, lambda _s, _u, p=bad_payload: p)
            self.assertFalse(res["passed"])
            self.assertIsNone(res["output"])
            self.assertTrue(any("invalid JSON" in err for err in res["schema_errors"]))

    def test_fill_object_handles_malformed_schema_shapes(self) -> None:
        out = rn._fill_object({"properties": "bad", "required": 123}, {"status": "OK"})
        self.assertEqual(out, {"status": "OK"})

    def test_load_columns_rejects_corrupt_and_malformed_contracts(self) -> None:
        with self.assertRaises(ValueError):
            rn._load_columns([])
        with self.assertRaises(ValueError):
            rn._load_columns(["bad\x00path.json"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, content in (
                ("corrupt.json", "{not-json"),
                ("missing_cols.json", json.dumps({"stage": "L1"})),
                ("non_list_cols.json", json.dumps({"stage": "L1", "columns": "bad"})),
                ("scalar.json", json.dumps("not-an-object")),
                ("bad_item.json", json.dumps({"stage": "L1", "columns": [123]})),
            ):
                p = root / name
                p.write_text(content, encoding="utf-8")
                with self.assertRaises(ValueError, msg=name):
                    rn._load_columns(p)

    def test_runner_main_returns_exit_2_on_corrupt_or_non_dict_case_and_bad_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            contracts_file = root / "L1.json"
            contracts_file.write_text(
                json.dumps({"stage": "L1", "columns": [_minimal_contract()]}),
                encoding="utf-8",
            )
            corrupt_case = root / "corrupt_case.json"
            corrupt_case.write_text("{bad-json", encoding="utf-8")
            list_case = root / "list_case.json"
            list_case.write_text("[1, 2, 3]", encoding="utf-8")

            for argv in (
                ["--contracts", str(contracts_file), "--case", str(corrupt_case), "--echo"],
                ["--contracts", str(contracts_file), "--case", str(list_case), "--echo"],
                ["--contracts", str(root / "missing.json"), "--case", str(list_case), "--echo"],
                ["--contracts", str(contracts_file), "--case", "bad\x00.json", "--echo"],
                ["--contracts", str(contracts_file), "--case", "   ", "--echo"],
            ):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = rn.main(argv)
                self.assertEqual(code, 2, f"argv={argv} stderr={err.getvalue()!r}")
                self.assertIn("error:", err.getvalue())


class EvaluateHardeningTests(unittest.TestCase):
    def test_summarise_and_compare_ignore_missing_and_non_finite_judge_scores(self) -> None:
        records_a = [
            {
                "schema_pass": True,
                "clean": True,
                "insufficient": False,
                "judge": {
                    "verdict": "pass",
                    "scores": {
                        "usefulness": float("nan"),
                        "faithfulness": float("inf"),
                    },
                },
            },
            {
                "schema_pass": True,
                "clean": True,
                "insufficient": False,
                "judge": {
                    "verdict": "pass",
                    "scores": {
                        "usefulness": True,
                        "faithfulness": "bad",
                    },
                },
            },
        ]
        records_b = [
            {
                "schema_pass": True,
                "clean": True,
                "insufficient": False,
                "judge": {
                    "verdict": "pass",
                    "scores": {"usefulness": 4.0},
                },
            }
        ]
        sum_a = ev._summarise(records_a)
        sum_b = ev._summarise(records_b)
        self.assertIsNone(sum_a["judge_mean"]["usefulness"])
        self.assertEqual(sum_b["judge_mean"]["usefulness"], 4.0)
        # Strict JSON serialization succeeds (no NaN/Inf)
        json.dumps({"a": sum_a, "b": sum_b}, allow_nan=False)
        # Compare handles None vs finite without TypeError
        cmp_res = ev.compare({"L1-001": sum_a}, {"L1-001": sum_b})
        self.assertEqual(cmp_res["L1-001"], "tie")

    def test_load_cases_rejects_non_dict_corrupt_and_null_byte_paths(self) -> None:
        with self.assertRaises(ValueError):
            ev.load_cases(["bad\x00.json"])
        with self.assertRaises(ValueError):
            ev.load_cases(["   "])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_list = root / "bad_list.json"
            bad_list.write_text("[1, 2]", encoding="utf-8")
            with self.assertRaises(ValueError):
                ev.load_cases([str(bad_list)])

            corrupt = root / "corrupt.json"
            corrupt.write_text("{broken", encoding="utf-8")
            with self.assertRaises(ValueError):
                ev.load_cases([str(corrupt)])

    def test_evaluate_main_returns_exit_2_on_bad_out_path_and_corrupt_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            contracts_file = root / "L1.json"
            contracts_file.write_text(
                json.dumps({"stage": "L1", "columns": [_minimal_contract()]}),
                encoding="utf-8",
            )
            valid_case = root / "case.json"
            valid_case.write_text(json.dumps({"user_input": {"keyword": "seo"}}), encoding="utf-8")
            corrupt_case = root / "corrupt_case.json"
            corrupt_case.write_text("{broken", encoding="utf-8")

            for argv in (
                ["--contracts", str(contracts_file), "--cases", str(valid_case), "--echo", "--out", "   "],
                ["--contracts", str(contracts_file), "--cases", str(valid_case), "--echo", "--out", "bad\x00.json"],
                # Directory path cannot be opened for writing
                ["--contracts", str(contracts_file), "--cases", str(valid_case), "--echo", "--out", str(root)],
                ["--contracts", str(contracts_file), "--cases", str(corrupt_case), "--echo"],
                ["--contracts", str(root / "missing.json"), "--cases", str(valid_case), "--echo"],
            ):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = ev.main(argv)
                self.assertEqual(code, 2, f"argv={argv} stderr={err.getvalue()!r}")
                self.assertIn("error:", err.getvalue())


class ContractReportHardeningTests(unittest.TestCase):
    def test_build_report_survives_malformed_contract_fields(self) -> None:
        malformed_contract = {
            "field_id": "L1-001",
            "field_name": "malformed",
            "reads": ["not-a-dict", {"ref": "L1-000.value", "required": True}],
            "output_schema": {
                "type": "object",
                "required": 123,  # non-list required
                "properties": {
                    "status": {"type": "string", "enum": ["OK", "INSUFFICIENT_INPUT"]},
                    "missing": {"type": "array", "items": {"type": "string"}},
                    "value": {"type": "string"},
                },
            },
            "system_instruction": "not-a-dict",
        }
        malformed_schema_contract = {
            "field_id": "L1-002",
            "field_name": "bad_schema",
            "reads": "not-a-list",
            "output_schema": "not-a-dict",
            "system_instruction": {"rules": "not-a-list"},
        }
        spec = [
            {"field_id": "L1-001", "field_name": "malformed", "waterfall_level": 1},
            {"field_id": "L1-002", "field_name": "bad_schema", "waterfall_level": 1},
        ]
        report = cr.build_report(
            spec,
            {"L1": [malformed_contract, malformed_schema_contract]},
            frozenset(),
        )
        self.assertEqual(report["coverage"]["overall"]["in_spec"], 2)
        self.assertEqual(report["coverage"]["overall"]["with_contract"], 2)
        self.assertTrue(all(math.isfinite(v) for v in (report["coverage"]["overall"]["percent"],)))

    def test_contract_report_main_returns_exit_2_on_null_bytes_and_skips_non_dict_spec_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec_file = root / "spec.json"
            spec_file.write_text(
                json.dumps(
                    {
                        "columns": [
                            "skip-non-dict",
                            {"missing_field_id": True},
                            {"field_id": "L1-001", "field_name": "ok", "waterfall_level": 1},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            contracts_dir = root / "contracts"
            contracts_dir.mkdir()
            (contracts_dir / "L1.json").write_text(
                json.dumps({"stage": "L1", "columns": [_minimal_contract()]}),
                encoding="utf-8",
            )

            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cr.main(["--spec", str(spec_file), "--contracts", str(contracts_dir), "--json"])
            self.assertEqual(code, 0, err.getvalue())
            data = json.loads(out.getvalue())
            self.assertEqual(data["coverage"]["overall"]["in_spec"], 1)

            for argv in (
                ["--spec", "bad\x00.json", "--contracts", str(contracts_dir)],
                ["--spec", str(spec_file), "--contracts", "bad\x00dir"],
                ["--spec", str(spec_file), "--contracts", str(contracts_dir), "--brief", "bad\x00.md"],
                ["--spec", str(spec_file), "--contracts", str(contracts_dir), "--md", "   "],
                ["--spec", str(spec_file), "--contracts", str(contracts_dir), "--md", "bad\x00.md"],
            ):
                err2 = io.StringIO()
                with contextlib.redirect_stderr(err2):
                    rc = cr.main(argv)
                self.assertEqual(rc, 2, f"argv={argv}")
                self.assertIn("error:", err2.getvalue())


if __name__ == "__main__":
    unittest.main()
