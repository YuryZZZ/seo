"""Tests for TASK-144: contract_report false-positive fixes, L5-908 W2 fix, and offline 60-column harness CLI.

Run from waterfall-contracts/:
    python -m unittest tests.test_contract_report_and_offline_harness -v
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

WORKSPACE = Path(__file__).resolve().parent.parent
REPO_ROOT = WORKSPACE.parent
CONTRACTS_DIR = WORKSPACE / "contracts"
BRIEF_PATH = WORKSPACE / "spec" / "BRIEF_FIELDS.md"
CASE_PATH = WORKSPACE / "cases" / "sample_synthetic_case.json"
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

if str(WORKSPACE) not in sys.path:
    sys.path.insert(0, str(WORKSPACE))

from harness import evaluate as ev  # noqa: E402
from harness import runner as rn  # noqa: E402

_cr_spec = importlib.util.spec_from_file_location(
    "contract_report_task144", WORKSPACE / "scripts" / "contract_report.py"
)
assert _cr_spec is not None and _cr_spec.loader is not None
cr = importlib.util.module_from_spec(_cr_spec)
_cr_spec.loader.exec_module(cr)

_vc_spec = importlib.util.spec_from_file_location(
    "validate_contracts_task144", WORKSPACE / "scripts" / "validate_contracts.py"
)
assert _vc_spec is not None and _vc_spec.loader is not None
vc = importlib.util.module_from_spec(_vc_spec)
_vc_spec.loader.exec_module(vc)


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


class ContractReportFixTests(unittest.TestCase):
    @unittest.skipUnless(
        SPEC_PATH.is_file() and CONTRACTS_DIR.is_dir(),
        "real spec or contracts directory not present",
    )
    def test_contract_report_has_zero_dangling_reads_w2_and_w6(self):
        out, err = io.StringIO(), io.StringIO()
        argv = ["--spec", str(SPEC_PATH), "--contracts", str(CONTRACTS_DIR), "--json"]
        if BRIEF_PATH.is_file():
            argv += ["--brief", str(BRIEF_PATH)]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cr.main(argv)
        self.assertEqual(code, 0, err.getvalue())
        report = json.loads(out.getvalue())
        self.assertEqual(report["coverage"]["overall"]["in_spec"], 60)
        self.assertEqual(report["coverage"]["overall"]["with_contract"], 60)
        self.assertEqual(report["data_flow"]["dangling_reads"], [])
        self.assertEqual(report["warning_counts"]["W1"], 0)
        self.assertEqual(report["warning_counts"]["W2"], 0)
        self.assertEqual(report["warning_counts"]["W6"], 0)

    @unittest.skipUnless(
        SPEC_PATH.is_file() and CONTRACTS_DIR.is_dir(),
        "real spec or contracts directory not present",
    )
    def test_validate_contracts_passes_60_passed_0_failed(self):
        out, err = io.StringIO(), io.StringIO()
        argv = ["--spec", str(SPEC_PATH), "--contracts", str(CONTRACTS_DIR)]
        if BRIEF_PATH.is_file():
            argv += ["--brief", str(BRIEF_PATH)]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = vc.main(argv)
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("60 passed, 0 failed", out.getvalue())

    def test_status_reads_are_not_dangling_and_status_stays_out_of_outputs(self):
        producer = _contract("L1-905", props={"value": {"type": "string"}})
        valid_reader = _contract("L1-005", reads=["L1-905.status"])
        bad_reader = _contract("L2-101", reads=["L1-905.does_not_exist"])
        spec = [_spec_col("L1-905", 1), _spec_col("L1-005", 1), _spec_col("L2-101", 2)]
        report = cr.build_report(
            spec,
            {"L1": [producer, valid_reader], "L2": [bad_reader]},
            set(),
        )
        dangling = report["data_flow"]["dangling_reads"]
        self.assertEqual(len(dangling), 1)
        self.assertEqual(dangling[0]["reader"], "L2-101")
        self.assertEqual(dangling[0]["ref"], "L1-905.does_not_exist")
        edge_outputs = {e["output"] for e in report["data_flow"]["edges"]}
        self.assertNotIn("status", edge_outputs)
        self.assertNotIn("missing", edge_outputs)

    def test_w6_skips_array_item_numbers_but_flags_top_level_numbers(self):
        array_item_num = _contract(
            "L2-902",
            props={
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["priority", "source_ref"],
                        "properties": {
                            "priority": {"type": "integer"},
                            "source_ref": {"type": "string"},
                        },
                    },
                }
            },
        )
        top_level_num = _contract("L2-903", props={"score": {"type": "integer"}})
        report = cr.build_report([], {"L2": [array_item_num, top_level_num]}, set())
        w6 = [w for w in report["warnings"] if w["code"] == "W6"]
        self.assertEqual([w["field_id"] for w in w6], ["L2-903"])


class OfflineHarnessCliTests(unittest.TestCase):
    @unittest.skipUnless(
        CONTRACTS_DIR.is_dir() and CASE_PATH.is_file(),
        "real contracts or sample case not present",
    )
    def test_runner_cli_contracts_directory_echo_runs_all_60_columns(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rn.main(
                ["--contracts", str(CONTRACTS_DIR), "--case", str(CASE_PATH), "--echo"]
            )
        self.assertEqual(code, 0)
        lines = [line for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 60)
        results = [json.loads(line) for line in lines]
        self.assertTrue(results[0]["field_id"].startswith("L1-"))
        self.assertTrue(results[-1]["field_id"].startswith("L7-"))
        failed = [r["field_id"] for r in results if not r["passed"]]
        self.assertEqual(failed, [])

    @unittest.skipUnless(
        CONTRACTS_DIR.is_dir() and CASE_PATH.is_file(),
        "real contracts or sample case not present",
    )
    def test_runner_cli_supports_multiple_contract_files(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rn.main(
                [
                    "--contracts",
                    str(CONTRACTS_DIR / "L1.json"),
                    str(CONTRACTS_DIR / "L2.json"),
                    "--case",
                    str(CASE_PATH),
                    "--echo",
                ]
            )
        self.assertEqual(code, 0)
        lines = [line for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 16)
        self.assertTrue(all(json.loads(line)["passed"] for line in lines))

    @unittest.skipUnless(
        CONTRACTS_DIR.is_dir() and CASE_PATH.is_file(),
        "real contracts or sample case not present",
    )
    def test_evaluate_cli_contracts_directory_echo_exits_0_with_zero_writer_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, "eval_echo_report.json")
            err = io.StringIO()
            with mock.patch.dict(os.environ, {}, clear=False), contextlib.redirect_stderr(err):
                for key in list(os.environ):
                    if key.startswith(("EVAL_", "OPENAI_", "ANTHROPIC_", "GEMINI_", "GOOGLE_API_", "DEEPSEEK_")):
                        os.environ.pop(key, None)
                code = ev.main(
                    [
                        "--contracts",
                        str(CONTRACTS_DIR),
                        "--cases",
                        str(CASE_PATH),
                        "--echo",
                        "--out",
                        out_path,
                    ]
                )
            self.assertEqual(code, 0, err.getvalue())
            with open(out_path, encoding="utf-8") as handle:
                report = json.load(handle)

        self.assertEqual(len(report["summary"]), 60)
        self.assertEqual(len(report["cases"]), 1)
        columns = report["cases"][0]["columns"]
        self.assertEqual(len(columns), 60)
        self.assertTrue(all(c["schema_pass"] for c in columns))
        self.assertTrue(all(c["clean"] for c in columns))

    def test_evaluate_cli_requires_writer_prefix_or_echo(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as cm:
                ev.main(["--contracts", str(CONTRACTS_DIR / "L1.json"), "--cases", str(CASE_PATH)])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("--echo", err.getvalue())


if __name__ == "__main__":
    unittest.main()
