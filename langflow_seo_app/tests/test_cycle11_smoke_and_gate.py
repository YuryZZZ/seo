"""Cycle 11 tests for cross-vendor judge coverage transparency and --require-cross-vendor gate."""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app import verify_release as vr

EXPECTED_SAME_VENDOR_FIELDS = [
    "L4-902",
    "L4-911",
    "L5-905",
    "L5-907",
    "L7-604",
    "L7-612",
]


def _write_synthetic_nodes(nodes_dir: Path) -> None:
    nodes_dir.mkdir(parents=True, exist_ok=True)
    (nodes_dir / "clean_node.py").write_text(
        "import json\nfrom pathlib import Path\n\ndef run() -> dict:\n    return {'ok': True}\n",
        encoding="utf-8",
    )


def _write_synthetic_flows(flows_dir: Path) -> None:
    flows_dir.mkdir(parents=True, exist_ok=True)
    flow1 = {
        "metadata": {
            "flow_id": "01_synthetic_intake",
            "active_field_ids": ["L1-000", "L1-902", "L1-905"],
        },
        "data": {
            "nodes": [
                {"id": "Brief_Intake", "data": {"type": "BriefIntakeNode", "node": {"template": {}}}},
                {
                    "id": "L1_902",
                    "data": {
                        "type": "ColumnLLMNode",
                        "node": {"template": {"field_id": {"value": "L1-902"}, "is_deterministic": {"value": True}}},
                    },
                },
                {
                    "id": "L1_905",
                    "data": {
                        "type": "ColumnLLMNode",
                        "node": {
                            "template": {
                                "field_id": {"value": "L1-905"},
                                "is_deterministic": {"value": False},
                                "model_name": {"value": "deepseek-reasoner"},
                                "fallback_model": {"value": "deepseek-chat"},
                            }
                        },
                    },
                },
            ]
        },
    }
    flow2 = {
        "metadata": {
            "flow_id": "02_synthetic_writing",
            "active_field_ids": ["L5-903"],
        },
        "data": {
            "nodes": [
                {
                    "id": "L5_903",
                    "data": {
                        "type": "ColumnLLMNode",
                        "node": {
                            "template": {
                                "field_id": {"value": "L5-903"},
                                "is_deterministic": {"value": False},
                                "model_name": {"value": "claude-sonnet-5-6"},
                                "fallback_model": {"value": "deepseek-reasoner"},
                            }
                        },
                    },
                }
            ]
        },
    }
    (flows_dir / "01_synthetic_intake.json").write_text(json.dumps(flow1), encoding="utf-8")
    (flows_dir / "02_synthetic_writing.json").write_text(json.dumps(flow2), encoding="utf-8")


def _write_synthetic_policy(policy_path: Path, columns: dict[str, dict[str, Any]]) -> None:
    policy = {
        "version": 1,
        "updated_at": "2027-01-02T00:00:00Z",
        "defaults": {
            "model_id": "deepseek-chat",
            "fallback_model": "deepseek-reasoner",
            "score": 0.0,
            "judge_model": "",
        },
        "columns": columns,
    }
    policy_path.write_text(json.dumps(policy), encoding="utf-8")


def test_verify_release_remains_stdlib_only() -> None:
    src = Path(vr.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported - {"langflow_seo_app"} <= sys.stdlib_module_names


def test_real_repo_default_mode_passes_and_surfaces_judge_vendor_summary(
    capsys: pytest.CaptureFixture[str],
) -> None:
    report = vr.verify_release(
        require_cross_vendor=False,
        check_langfuse=False,
        allow_secret_manager=False,
    )
    assert report["passed"] is True
    assert report["failed_checks"] == []

    summary = report["judge_vendor_summary"]
    assert set(summary.keys()) >= {
        "cross_vendor_count",
        "same_vendor_count",
        "same_vendor_fields",
        "unknown_vendor_fields",
        "judge_split",
        "passed",
        "summary",
        "status",
    }
    assert summary["passed"] is True
    assert summary["status"] == "WARN"
    assert summary["cross_vendor_count"] == 38
    assert summary["same_vendor_count"] == 6
    assert summary["same_vendor_fields"] == EXPECTED_SAME_VENDOR_FIELDS
    assert summary["unknown_vendor_fields"] == []
    assert summary["judge_split"] == {
        "claude-sonnet-5-6": 36,
        "deepseek-chat": 6,
        "deepseek-reasoner": 2,
    }
    assert "38/44 cross-vendor" in summary["summary"]
    assert "6/44 same-vendor" in summary["summary"]
    for fid in EXPECTED_SAME_VENDOR_FIELDS:
        assert fid in summary["summary"]

    rc = vr.main(["--no-secret-manager"])
    md_out = capsys.readouterr().out
    assert rc == 0
    assert "| `judge_vendors` | WARN |" in md_out
    assert "38/44 cross-vendor, 6/44 same-vendor" in md_out
    assert "## Judge Vendor Coverage" in md_out
    for fid in EXPECTED_SAME_VENDOR_FIELDS:
        assert fid in md_out


def test_real_repo_require_cross_vendor_exits_1_listing_same_vendor_fields(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc_md = vr.main(["--no-secret-manager", "--require-cross-vendor"])
    md_out = capsys.readouterr().out
    assert rc_md == 1
    assert "**Verdict:** `FAIL`" in md_out
    assert "| `judge_vendors` | FAIL |" in md_out
    for fid in EXPECTED_SAME_VENDOR_FIELDS:
        assert fid in md_out

    rc_json = vr.main(["--no-secret-manager", "--require-cross-vendor", "--json"])
    json_out = capsys.readouterr().out
    assert rc_json == 1
    parsed = json.loads(json_out)
    assert parsed["passed"] is False
    assert "judge_vendors" in parsed["enabled_checks"]
    assert parsed["failed_checks"] == ["judge_vendors"]
    jv = parsed["judge_vendor_summary"]
    assert jv["passed"] is False
    assert jv["status"] == "FAIL"
    assert jv["cross_vendor_count"] == 38
    assert jv["same_vendor_count"] == 6
    assert jv["same_vendor_fields"] == EXPECTED_SAME_VENDOR_FIELDS


def test_synthetic_100pct_cross_vendor_passes_strict_gate(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nodes_dir = tmp_path / "nodes"
    _write_synthetic_nodes(nodes_dir)
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy_cross.json"
    _write_synthetic_policy(
        policy_path,
        {
            "L1-905": {
                "model_id": "deepseek-reasoner",
                "fallback_model": "deepseek-chat",
                "prompt_variant": "field_tailored_v3",
                "score": 0.85,
                "judge_model": "claude-sonnet-5-6",
            },
            "L5-903": {
                "model_id": "claude-sonnet-5-6",
                "fallback_model": "deepseek-reasoner",
                "prompt_variant": "field_tailored_v3",
                "score": 0.90,
                "judge_model": "deepseek-reasoner",
            },
        },
    )

    rc = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--no-secret-manager",
            "--require-cross-vendor",
            "--json",
        ]
    )
    out = capsys.readouterr().out
    assert rc == 0
    parsed = json.loads(out)
    assert parsed["passed"] is True
    assert parsed["failed_checks"] == []
    jv = parsed["judge_vendor_summary"]
    assert jv["passed"] is True
    assert jv["status"] == "PASS"
    assert jv["cross_vendor_count"] == 2
    assert jv["same_vendor_count"] == 0
    assert jv["same_vendor_fields"] == []
    assert jv["unknown_vendor_fields"] == []
    assert jv["judge_split"] == {"claude-sonnet-5-6": 1, "deepseek-reasoner": 1}


def test_unknown_vendor_fails_strict_gate_and_warns_by_default(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nodes_dir = tmp_path / "nodes"
    _write_synthetic_nodes(nodes_dir)
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy_unknown.json"
    _write_synthetic_policy(
        policy_path,
        {
            "L1-905": {
                "model_id": "deepseek-reasoner",
                "fallback_model": "deepseek-chat",
                "prompt_variant": "field_tailored_v3",
                "score": 0.85,
                "judge_model": "",
            },
            "L5-903": {
                "model_id": "claude-sonnet-5-6",
                "fallback_model": "deepseek-reasoner",
                "prompt_variant": "field_tailored_v3",
                "score": 0.90,
                "judge_model": "other-unknown-judge",
            },
        },
    )

    default_res = vr.check_judge_vendors(policy_path)
    assert default_res["passed"] is True
    assert default_res["status"] == "WARN"
    assert default_res["unknown_vendor_fields"] == ["L1-905", "L5-903"]

    rc_fail = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--no-secret-manager",
            "--require-cross-vendor",
        ]
    )
    md_out = capsys.readouterr().out
    assert rc_fail == 1
    assert "| `judge_vendors` | FAIL |" in md_out
    assert "Unknown-Vendor Fields" in md_out
    assert "L1-905" in md_out
    assert "L5-903" in md_out
