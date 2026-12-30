"""Focused regression tests for TASK-148: L5-908 rules_override alignment with waterfall-contracts/contracts/L5.json."""

from __future__ import annotations

import copy
import importlib.util
import json
import shutil
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
PATCH_SCRIPT_PATH = APP_ROOT / "scripts" / "patch_and_validate_waterfall_v4_8_17_spec.py"
CONTRACTS_DIR = REPO_ROOT / "waterfall-contracts" / "contracts"
L5_CONTRACT_PATH = CONTRACTS_DIR / "L5.json"
CONTRACT_REPORT_PATH = REPO_ROOT / "waterfall-contracts" / "scripts" / "contract_report.py"
PROD_SPEC_PATH = APP_ROOT / "data" / "imports" / "enterprise_v2" / "full_v3_clean_60col_production_spec.json"


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


patch_mod = _load_module("task148_patch_v4_8_17", PATCH_SCRIPT_PATH)
report_mod = _load_module("task148_contract_report", CONTRACT_REPORT_PATH)


def _l5_908_contract() -> dict[str, Any]:
    doc = json.loads(L5_CONTRACT_PATH.read_text(encoding="utf-8"))
    matches = [col for col in doc.get("columns", []) if col.get("field_id") == "L5-908"]
    assert len(matches) == 1, "Expected exactly one L5-908 column in contracts/L5.json"
    return matches[0]


def test_l5_908_rules_override_matches_l5_contract() -> None:
    l5_908 = _l5_908_contract()
    contract_rules = l5_908["system_instruction"]["rules"]
    patch_rules = patch_mod._column_contract_patches()["L5-908"]["rules_override"]

    assert patch_rules == contract_rules
    assert all("L4-901.value" not in rule for rule in patch_rules)
    assert "L5-907.items" in patch_rules[1]
    assert "source_ref" in patch_rules[1]


def test_l5_908_rules_override_triggers_zero_w2_warnings() -> None:
    l5_908 = copy.deepcopy(_l5_908_contract())
    l5_908["system_instruction"]["rules"] = list(
        patch_mod._column_contract_patches()["L5-908"]["rules_override"]
    )
    warnings = report_mod._lint_contract(l5_908, frozenset())
    w2_warnings = [w for w in warnings if w[0] == "W2"]
    assert w2_warnings == []


def test_sync_stage_contracts_is_noop_on_current_contracts(tmp_path: Path) -> None:
    for stage in ("L1", "L4", "L5", "L6"):
        shutil.copy2(CONTRACTS_DIR / f"{stage}.json", tmp_path / f"{stage}.json")

    modified = patch_mod.sync_stage_contracts_v4_8_17(tmp_path)
    assert modified == [], f"Expected --sync-contracts to be a no-op, but modified: {modified}"


def test_apply_patches_aligns_l5_908_rules_idempotently() -> None:
    l5_908_contract_rules = _l5_908_contract()["system_instruction"]["rules"]
    spec = json.loads(PROD_SPEC_PATH.read_text(encoding="utf-8"))
    for col in spec["columns"]:
        if col.get("field_id") == "L5-908":
            col["system_instruction"]["rules"][1] = (
                "Copy narration_text verbatim from the beat's narration_text, "
                "and set narration_ref to L4-901.value when non-empty."
            )
            break

    patched, changes = patch_mod.apply_v4_8_17_patches(spec)
    assert "L5-908.system_instruction.rules updated" in changes
    l5_908_patched = next(c for c in patched["columns"] if c["field_id"] == "L5-908")
    assert l5_908_patched["system_instruction"]["rules"] == l5_908_contract_rules

    repatched, second_changes = patch_mod.apply_v4_8_17_patches(patched)
    assert second_changes == []
    assert repatched == patched
