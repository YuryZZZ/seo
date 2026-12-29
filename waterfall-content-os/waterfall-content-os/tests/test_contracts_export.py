"""Tests for 60-column contract loading & merging in export_full_v3_spec_json.py."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = APP_ROOT / "scripts"
CONTRACTS_DIR = REPO_ROOT / "waterfall-contracts" / "contracts"
BRIEF_FIELDS_PATH = REPO_ROOT / "waterfall-contracts" / "spec" / "BRIEF_FIELDS.md"
CLAUDE_VALIDATOR_PATH = REPO_ROOT / "scripts" / "claude_validate_waterfall_spec.py"
CONTRACTS_VALIDATOR_PATH = REPO_ROOT / "waterfall-contracts" / "scripts" / "validate_contracts.py"
PROD_SPEC_PATH = APP_ROOT / "data" / "imports" / "enterprise_v2" / "full_v3_clean_60col_production_spec.json"
ROOT_V48_SPEC_PATH = REPO_ROOT / "full_enterprise_waterfall_v4_8_audit_clean.json"


def _load_exporter() -> Any:
    path = SCRIPTS_DIR / "export_full_v3_spec_json.py"
    spec = importlib.util.spec_from_file_location("export_full_v3_spec_json_contracts_test", str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


exporter = _load_exporter()


@pytest.fixture(scope="module")
def exported_spec_and_path(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], Path]:
    out_path = tmp_path_factory.mktemp("contracts_export") / "fresh_export.json"
    prod_mtime_before = PROD_SPEC_PATH.stat().st_mtime_ns if PROD_SPEC_PATH.exists() else None
    root_mtime_before = ROOT_V48_SPEC_PATH.stat().st_mtime_ns if ROOT_V48_SPEC_PATH.exists() else None

    rc = exporter.main(["--output", str(out_path)])
    assert rc == 0
    assert out_path.is_file()

    if prod_mtime_before is not None:
        assert PROD_SPEC_PATH.stat().st_mtime_ns == prod_mtime_before
    if root_mtime_before is not None:
        assert ROOT_V48_SPEC_PATH.stat().st_mtime_ns == root_mtime_before

    spec = json.loads(out_path.read_text(encoding="utf-8"))
    return spec, out_path


@pytest.fixture(scope="module")
def raw_contracts_by_id() -> dict[str, tuple[str, dict[str, Any]]]:
    by_id: dict[str, tuple[str, dict[str, Any]]] = {}
    for stage_file in sorted(CONTRACTS_DIR.glob("L*.json")):
        doc = json.loads(stage_file.read_text(encoding="utf-8"))
        version = doc["contract_version"]
        for col in doc["columns"]:
            by_id[col["field_id"]] = (version, col)
    return by_id


def test_fresh_export_embeds_all_60_contracts_and_insufficient_input_behavior(
    exported_spec_and_path: tuple[dict[str, Any], Path],
    raw_contracts_by_id: dict[str, tuple[str, dict[str, Any]]],
) -> None:
    spec, _ = exported_spec_and_path
    cols = spec["columns"]
    assert len(cols) == 60
    assert len(spec["retired_columns"]) == 176
    assert len(raw_contracts_by_id) == 60

    applied = spec["contracts_applied"]
    assert applied["columns_with_contract"] == 60
    assert applied["columns_without_contract"] == 0
    assert applied["whole_column_refs_remaining"] == 0
    assert applied["stages"] == ["L1", "L2", "L3", "L4", "L5", "L6", "L7"]

    audit = spec["wiring_verification_audit"]
    assert audit["columns_with_input_contract"] == 60
    assert audit["columns_with_insufficient_input_behavior"] == 60

    for col in cols:
        fid = col["field_id"]
        expected_version, raw = raw_contracts_by_id[fid]

        ic = col.get("input_contract")
        assert isinstance(ic, dict), f"{fid}: missing input_contract"
        assert ic.get("contract_version") == expected_version
        assert ic.get("reads") == raw["reads"]

        oc = col.get("output_contract")
        assert isinstance(oc, dict), f"{fid}: missing output_contract"
        assert oc.get("output_type") == "json"
        js = oc.get("json_schema")
        assert isinstance(js, dict), f"{fid}: missing output_contract.json_schema"
        assert js.get("$schema") == exporter.DRAFT_2020_12
        assert js.get("properties") == raw["output_schema"]["properties"]
        assert js.get("required") == raw["output_schema"]["required"]
        assert js["properties"]["status"]["enum"] == ["OK", "INSUFFICIENT_INPUT"]
        assert "missing" in js["properties"]

        assert col.get("insufficient_input_behavior") == raw["on_missing_input"]
        si = col.get("system_instruction") or {}
        assert si.get("on_missing_input") == raw["on_missing_input"]
        assert si.get("contract_version") == expected_version
        assert "{{" not in json.dumps(si, ensure_ascii=False)


def test_fresh_export_passes_claude_validator(
    exported_spec_and_path: tuple[dict[str, Any], Path],
) -> None:
    _, out_path = exported_spec_and_path
    proc = subprocess.run(
        [sys.executable, str(CLAUDE_VALIDATOR_PATH), str(out_path)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "27 passed, 0 failed" in proc.stdout


def test_fresh_export_passes_contracts_validator(
    exported_spec_and_path: tuple[dict[str, Any], Path],
) -> None:
    _, out_path = exported_spec_and_path
    proc = subprocess.run(
        [
            sys.executable,
            str(CONTRACTS_VALIDATOR_PATH),
            "--spec",
            str(out_path),
            "--contracts",
            str(CONTRACTS_DIR),
            "--brief",
            str(BRIEF_FIELDS_PATH),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "60 passed, 0 failed" in proc.stdout
