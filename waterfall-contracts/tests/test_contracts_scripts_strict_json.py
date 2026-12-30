"""Strict RFC-8259 JSON (`allow_nan=False`) AST & runtime tests for waterfall-contracts/scripts/*.py (TASK-240).

Run from repo root:
    python -m unittest discover -s waterfall-contracts/tests -p "test_*.py" -q
"""

from __future__ import annotations

import ast
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

WORKSPACE = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = WORKSPACE / "scripts"
REPO_ROOT = WORKSPACE.parent

EXPECTED_SCRIPTS = (
    "apply_contracts_to_spec.py",
    "contract_report.py",
    "make_case.py",
    "validate_contracts.py",
)


def _load_script_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load script module from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ContractsScriptsStrictJsonTests(unittest.TestCase):
    def test_all_four_contracts_scripts_enforce_allow_nan_false(self) -> None:
        """AST gate: 100% of json.dump/json.dumps calls across all 4 waterfall-contracts/scripts/*.py pass allow_nan=False."""
        discovered = sorted(p.name for p in SCRIPTS_DIR.glob("*.py"))
        self.assertEqual(discovered, list(EXPECTED_SCRIPTS))

        violations: list[str] = []
        total_calls = 0

        for script_name in discovered:
            script_path = SCRIPTS_DIR / script_name
            tree = ast.parse(script_path.read_text(encoding="utf-8"), filename=str(script_path))
            file_calls = 0
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                is_json_dump = (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("dump", "dumps")
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "json"
                )
                if not is_json_dump:
                    continue
                file_calls += 1
                total_calls += 1
                allow_nan_kw = next(
                    (kw for kw in node.keywords if kw.arg == "allow_nan"),
                    None,
                )
                if (
                    allow_nan_kw is None
                    or not isinstance(allow_nan_kw.value, ast.Constant)
                    or allow_nan_kw.value.value is not False
                ):
                    violations.append(f"{script_name}:{node.lineno}")
            self.assertGreaterEqual(file_calls, 1, f"Expected >= 1 json.dump(s) call in {script_name}")

        self.assertEqual(
            violations,
            [],
            f"Found json.dump(s) calls missing allow_nan=False in waterfall-contracts/scripts: {violations}",
        )
        self.assertGreaterEqual(total_calls, 7)

    def test_contract_report_rejects_non_finite_floats(self) -> None:
        """Runtime proof: contract_report rejects NaN/Inf in legacy scan and --json output."""
        cr = _load_script_module("contract_report_task240", SCRIPTS_DIR / "contract_report.py")

        # 1. Legacy token scan uses strict json.dumps(..., allow_nan=False)
        with self.assertRaises(ValueError):
            cr._legacy_refs(
                [{"field_id": "L1-001", "system_instruction": {"bad": float("nan")}}],
                {"L1-001": "L1"},
                set(),
            )

        # 2. CLI --json serialization rejects NaN/Infinity
        spec_path = REPO_ROOT / "full_enterprise_waterfall_v4_8_audit_clean.json"
        contracts_dir = WORKSPACE / "contracts"
        brief_path = WORKSPACE / "spec" / "BRIEF_FIELDS.md"
        for bad_val in (float("nan"), float("inf"), float("-inf")):
            with (
                mock.patch.object(cr, "_load_json", return_value={"columns": []}),
                mock.patch.object(cr, "_load_contracts", return_value={}),
                mock.patch.object(cr, "_load_nullable", return_value=set()),
                mock.patch.object(
                    cr,
                    "build_report",
                    return_value={"warning_counts": {}, "bad_metric": bad_val},
                ),
            ):
                with self.assertRaises(ValueError):
                    cr.main(
                        [
                            "--spec",
                            str(spec_path),
                            "--contracts",
                            str(contracts_dir),
                            "--brief",
                            str(brief_path),
                            "--json",
                        ]
                    )

    def test_validate_contracts_rejects_non_finite_floats(self) -> None:
        """Runtime proof: validate_contracts rejects NaN/Inf in vendor-word check and --json output."""
        vc = _load_script_module("validate_contracts_task240", SCRIPTS_DIR / "validate_contracts.py")

        # 1. Vendor-word check uses strict json.dumps(..., allow_nan=False)
        with self.assertRaises(ValueError):
            vc._check_vendor_words({"bad": float("nan")}, lambda *_a: None)

        # 2. CLI --json serialization rejects NaN/Infinity
        spec_path = REPO_ROOT / "full_enterprise_waterfall_v4_8_audit_clean.json"
        contracts_dir = WORKSPACE / "contracts"
        brief_path = WORKSPACE / "spec" / "BRIEF_FIELDS.md"
        for bad_val in (float("nan"), float("inf"), float("-inf")):
            with (
                mock.patch.object(vc, "load_spec", return_value=[]),
                mock.patch.object(vc, "load_contracts", return_value={}),
                mock.patch.object(vc, "parse_brief_fields", return_value=set()),
                mock.patch.object(
                    vc,
                    "check_all",
                    return_value={"failures": [], "bad_metric": bad_val},
                ),
            ):
                with self.assertRaises(ValueError):
                    vc.main(
                        [
                            "--spec",
                            str(spec_path),
                            "--contracts",
                            str(contracts_dir),
                            "--brief",
                            str(brief_path),
                            "--json",
                        ]
                    )


if __name__ == "__main__":
    unittest.main()
