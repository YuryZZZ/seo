"""Unit & CLI tests for stdlib-only langflow_seo_app.verify_release."""
from __future__ import annotations

import ast
import base64
import json
import sys
import urllib.error
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app import verify_release as vr
from langflow_seo_app.shared.column_registry import ACTIVE_FIELD_ORDER
from langflow_seo_app.shared.excel_exporter import export_csv_bytes, export_xlsx_bytes


class _FakeHTTPResponse:
    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status = status
        self._raw = json.dumps(body).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        return None


def _clear_langfuse_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "SEO_LANGFUSE_HOST",
        "SEO_LANGFUSE_PUBLIC_KEY",
        "SEO_LANGFUSE_SECRET_KEY",
        "LANGFUSE_HOST",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
    ):
        monkeypatch.delenv(key, raising=False)


def _write_synthetic_nodes(nodes_dir: Path) -> None:
    nodes_dir.mkdir(parents=True, exist_ok=True)
    (nodes_dir / "clean_node.py").write_text(
        "import json\nfrom pathlib import Path\n\ndef run() -> dict:\n    return {'ok': True}\n",
        encoding="utf-8",
    )


def _write_synthetic_flows(
    flows_dir: Path,
    *,
    model_key: str = "model_name",
    model_val: str = "deepseek-chat",
    fallback_val: str = "deepseek-reasoner",
) -> None:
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
                                model_key: {"value": model_val},
                                "fallback_model": {"value": fallback_val},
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
            "active_field_ids": ["L4-301", "L4-302"],
        },
        "data": {
            "nodes": [
                {
                    "id": "L4_301",
                    "data": {
                        "type": "ColumnLLMNode",
                        "node": {
                            "template": {
                                "field_id": {"value": "L4-301"},
                                "is_deterministic": {"value": False},
                                "model_name": {"value": "deepseek-chat"},
                                "fallback_model": {"value": "deepseek-reasoner"},
                            }
                        },
                    },
                },
                {
                    "id": "L4_302",
                    "data": {
                        "type": "ColumnLLMNode",
                        "node": {
                            "template": {
                                "field_id": {"value": "L4-302"},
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
    (flows_dir / "01_synthetic_intake.json").write_text(json.dumps(flow1), encoding="utf-8")
    (flows_dir / "02_synthetic_writing.json").write_text(json.dumps(flow2), encoding="utf-8")


def _write_synthetic_policy(
    policy_path: Path,
    *,
    model_id: str = "deepseek-reasoner",
    fallback_model: str = "deepseek-chat",
    score_low: float = 0.62,
    include_l4_302: bool = True,
) -> None:
    columns: dict[str, Any] = {
        "L1-905": {
            "model_id": model_id,
            "fallback_model": fallback_model,
            "prompt_variant": "field_tailored_v3",
            "score": 0.85,
        },
        "L4-301": {
            "model_id": "deepseek-chat",
            "fallback_model": "deepseek-reasoner",
            "prompt_variant": "domain_precision_v2",
            "score": 0.91,
        },
    }
    if include_l4_302:
        columns["L4-302"] = {
            "model_id": "deepseek-chat",
            "fallback_model": "deepseek-reasoner",
            "prompt_variant": "editorial_precision",
            "score": score_low,
        }
    policy = {
        "version": 1,
        "updated_at": "2027-01-02T00:00:00Z",
        "defaults": {"model_id": "deepseek-chat", "fallback_model": "deepseek-reasoner", "score": 0.0},
        "columns": columns,
    }
    policy_path.write_text(json.dumps(policy), encoding="utf-8")


def _write_synthetic_pack(pack_dir: Path) -> None:
    pack_dir.mkdir(parents=True, exist_ok=True)
    (pack_dir / "article.html").write_text("<html><body><h1>Test</h1><p>Body</p></body></html>", encoding="utf-8")
    (pack_dir / "article.md").write_text("# Test\n\nBody text.\n", encoding="utf-8")
    faqs = [{"q": f"Question {i}?", "a": f"Answer {i}."} for i in range(1, 11)]
    (pack_dir / "faq_10_deep.json").write_text(json.dumps(faqs, indent=2), encoding="utf-8")
    schema = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "Organization", "name": "Costs & Contracts"},
            {"@type": "WebPage", "name": "Test Page"},
        ],
    }
    (pack_dir / "schema_graph.json").write_text(json.dumps(schema, indent=2), encoding="utf-8")
    audit = {"passed": True, "score_0_100": 98, "issues": [], "warnings": []}
    (pack_dir / "html_audit_report.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")

    headers = list(ACTIVE_FIELD_ORDER) + ["html_audit_score", "publish_status", "pipeline_status"]
    row = [f"val-{i}" for i in range(60)] + ["98", "AWAITING_HUMAN_REVIEW", "PASS"]
    (pack_dir / "webpage_63col.csv").write_bytes(export_csv_bytes(headers, [row]))
    (pack_dir / "webpage_63col.xlsx").write_bytes(export_xlsx_bytes(headers, [row]))


def test_verify_release_is_stdlib_only() -> None:
    src = Path(vr.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "openpyxl" not in imported
    assert "pandas" not in imported
    assert imported - {"langflow_seo_app"} <= sys.stdlib_module_names


def test_real_repo_passes_offline(capsys: pytest.CaptureFixture[str]) -> None:
    report = vr.verify_release(allow_secret_manager=False)
    assert report["enabled_checks"] == [
        "nodes_purity",
        "model_allowlist",
        "policy_scorecard",
        "prompt_domain_agnostic",
    ]
    assert report["checks"]["nodes_purity"]["passed"] is True
    assert report["checks"]["nodes_purity"]["files_checked"] >= 9
    assert report["checks"]["model_allowlist"]["passed"] is True
    assert report["checks"]["model_allowlist"]["flows_checked"] == 10
    assert report["checks"]["policy_scorecard"]["passed"] is True
    assert report["checks"]["policy_scorecard"]["scorecard"]["policy_status"] == "ok"
    assert report["checks"]["pack_validation"] is None
    assert report["checks"]["e2e_report"] is None

    agn = report["checks"]["prompt_domain_agnostic"]
    assert agn["columns_checked"] == 44
    if agn["passed"]:
        # Post-merge clean policy: all 4 always-on checks pass.
        assert report["passed"] is True
        assert report["failed_checks"] == []
        assert agn["offenders"] == []
        expected_rc = 0
        expected_verdict = "**Verdict:** `PASS`"
    else:
        # Pre-merge Cycle 8 policy: 32/44 legacy columns flag domain bleed; the other 3 checks pass.
        assert report["passed"] is False
        assert report["failed_checks"] == ["prompt_domain_agnostic"]
        assert len(agn["offenders"]) == 32
        assert all(set(o.keys()) == {"field_id", "matches"} and o["matches"] for o in agn["offenders"])
        expected_rc = 1
        expected_verdict = "**Verdict:** `FAIL`"

    rc_md = vr.main(["--no-secret-manager"])
    md_out = capsys.readouterr().out
    assert rc_md == expected_rc
    assert "# Release Readiness Gate" in md_out
    assert expected_verdict in md_out

    rc_json = vr.main(["--no-secret-manager", "--json"])
    json_out = capsys.readouterr().out
    assert rc_json == expected_rc
    parsed = json.loads(json_out)
    assert parsed["passed"] is (expected_rc == 0)
    assert parsed["checks"]["nodes_purity"]["passed"] is True
    assert parsed["checks"]["model_allowlist"]["passed"] is True


def test_nodes_purity_fails_on_forbidden_imports_and_syntax_error(tmp_path: Path) -> None:
    nodes_dir = tmp_path / "nodes"
    _write_synthetic_nodes(nodes_dir)
    (nodes_dir / "bad_import.py").write_text("from langflow_seo_app.shared import x\n", encoding="utf-8")
    (nodes_dir / "bad_parent.py").write_text("from ..shared import y\n", encoding="utf-8")
    (nodes_dir / "bad_syntax.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    rc = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--no-secret-manager",
            "--json",
        ]
    )
    assert rc == 1

    res = vr.check_nodes_purity(nodes_dir)
    assert res["passed"] is False
    by_file = {o["file"]: o for o in res["offenders"]}
    assert by_file["bad_import.py"]["kind"] == "forbidden_import"
    assert by_file["bad_parent.py"]["kind"] == "parent_relative_import"
    assert by_file["bad_syntax.py"]["kind"] == "syntax_error"


@pytest.mark.parametrize(
    "banned_model",
    [
        "gemini-2.5-flash",
        "claude-haiku-5-5",
        "gemini-3.1-pro-preview",
        "gemini-3-flash-preview",
        "legalai-v19.6",
        "custom-sft-endpoint",
    ],
)
def test_model_allowlist_fails_on_banned_policy_and_flow_models(
    tmp_path: Path,
    banned_model: str,
) -> None:
    nodes_dir = tmp_path / "nodes"
    _write_synthetic_nodes(nodes_dir)

    # 1) Banned model in policy
    flows_ok = tmp_path / "flows_ok"
    _write_synthetic_flows(flows_ok)
    policy_bad = tmp_path / "policy_bad.json"
    _write_synthetic_policy(policy_bad, model_id=banned_model)

    rep_pol = vr.verify_release(
        policy_path=policy_bad,
        flows_dir=flows_ok,
        nodes_dir=nodes_dir,
        allow_secret_manager=False,
    )
    assert rep_pol["passed"] is False
    assert "model_allowlist" in rep_pol["failed_checks"]
    off_pol = rep_pol["checks"]["model_allowlist"]["offenders"]
    assert any(o["file"] == "policy_bad.json" and o["field"] == "columns.L1-905.model_id" and o["model"] == banned_model for o in off_pol)

    # 2) Banned model in flow node (model_id and fallback_model)
    policy_ok = tmp_path / "policy_ok.json"
    _write_synthetic_policy(policy_ok)
    flows_bad = tmp_path / "flows_bad"
    _write_synthetic_flows(flows_bad, model_key="model_id", model_val=banned_model, fallback_val=banned_model)

    rc = vr.main(
        [
            "--policy",
            str(policy_ok),
            "--flows-dir",
            str(flows_bad),
            "--nodes-dir",
            str(nodes_dir),
            "--no-secret-manager",
        ]
    )
    assert rc == 1

    res_flow = vr.check_model_allowlist(policy_ok, flows_bad)
    assert res_flow["passed"] is False
    fields = {(o["file"], o["field"]) for o in res_flow["offenders"]}
    assert ("01_synthetic_intake.json", "L1_905.template.model_id") in fields
    assert ("01_synthetic_intake.json", "L1_905.template.fallback_model") in fields


def test_coverage_min_score_and_mocked_langfuse_pass_and_fail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _clear_langfuse_env(monkeypatch)
    nodes_dir = tmp_path / "nodes"
    _write_synthetic_nodes(nodes_dir)
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    # 2 of 3 LLM columns promoted => 66.67% LLM coverage; scores 0.85, 0.91
    _write_synthetic_policy(policy_path, include_l4_302=False)

    fake_pk = "pk-lf-test-secret-key"
    fake_sk = "sk-lf-test-secret-val"
    monkeypatch.setenv("SEO_LANGFUSE_HOST", "https://mock-langfuse.example.test")
    monkeypatch.setenv("SEO_LANGFUSE_PUBLIC_KEY", fake_pk)
    monkeypatch.setenv("SEO_LANGFUSE_SECRET_KEY", fake_sk)

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=10: _FakeHTTPResponse(200, {"version": 4, "prompt": "ok"}),
    )

    # Pass: coverage >= 60%, min_score >= 0.80, Langfuse 2/2 synced
    rc_pass = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--min-llm-coverage",
            "60",
            "--min-score",
            "0.80",
            "--check-langfuse",
            "--no-secret-manager",
            "--json",
        ]
    )
    pass_out = capsys.readouterr().out
    assert rc_pass == 0
    pass_data = json.loads(pass_out)
    assert pass_data["passed"] is True
    assert pass_data["checks"]["policy_scorecard"]["scorecard"]["langfuse_sync"]["synced_count"] == 2

    # Ensure zero secret leakage
    b64_tok = base64.b64encode(f"{fake_pk}:{fake_sk}".encode("utf-8")).decode("ascii")
    for forbidden in (fake_pk, fake_sk, b64_tok, "Authorization"):
        assert forbidden not in pass_out

    # Fail 1: --min-llm-coverage 80 (actual 66.67%)
    rc_cov_fail = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--min-llm-coverage",
            "80",
            "--no-secret-manager",
        ]
    )
    cov_md = capsys.readouterr().out
    assert rc_cov_fail == 1
    assert "llm_coverage_pct=66.67%" in cov_md

    # Fail 2: --min-score 0.90 (L1-905 has 0.85)
    rc_score_fail = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--min-score",
            "0.90",
            "--no-secret-manager",
        ]
    )
    _ = capsys.readouterr()
    assert rc_score_fail == 1

    # Fail 3: mocked Langfuse 404 on one prompt => missing_count=1
    def _partial_langfuse(req: Any, timeout: int = 10) -> _FakeHTTPResponse:
        if "seo-L4-301" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", hdrs=None, fp=None)  # type: ignore[arg-type]
        return _FakeHTTPResponse(200, {"version": 4, "prompt": "ok"})

    monkeypatch.setattr("urllib.request.urlopen", _partial_langfuse)
    rc_lf_fail = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--check-langfuse",
            "--no-secret-manager",
        ]
    )
    lf_md = capsys.readouterr().out
    assert rc_lf_fail == 1
    assert "missing=1" in lf_md
    for forbidden in (fake_pk, fake_sk, b64_tok, "Authorization"):
        assert forbidden not in lf_md

    # Fail 4: --check-langfuse without credentials must fail
    _clear_langfuse_env(monkeypatch)
    rc_lf_nocreds = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--check-langfuse",
            "--no-secret-manager",
        ]
    )
    _ = capsys.readouterr()
    assert rc_lf_nocreds == 1


def test_pack_validation_pass_and_defects(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    nodes_dir = tmp_path / "nodes"
    _write_synthetic_nodes(nodes_dir)
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    valid_pack = tmp_path / "valid_pack"
    _write_synthetic_pack(valid_pack)

    rc_ok = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--pack-dir",
            str(valid_pack),
            "--no-secret-manager",
            "--json",
        ]
    )
    ok_data = json.loads(capsys.readouterr().out)
    assert rc_ok == 0
    assert ok_data["passed"] is True
    pv = ok_data["checks"]["pack_validation"]
    assert pv["passed"] is True
    assert pv["faq_count"] == 10
    assert pv["schema_null_values"] == 0
    assert pv["html_audit_passed"] is True
    assert pv["xlsx_rows"] == 2
    assert pv["xlsx_cols"] == [63, 63]
    assert pv["xlsx_active_filled"] == 60

    # 1) Missing file
    missing_pack = tmp_path / "missing_pack"
    _write_synthetic_pack(missing_pack)
    (missing_pack / "article.md").unlink()
    rc_missing = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--pack-dir",
            str(missing_pack),
            "--no-secret-manager",
        ]
    )
    _ = capsys.readouterr()
    assert rc_missing == 1
    assert vr.check_pack_validation(missing_pack)["missing_files"] == ["article.md"]

    # 2) Null value in schema_graph.json
    null_pack = tmp_path / "null_pack"
    _write_synthetic_pack(null_pack)
    schema = json.loads((null_pack / "schema_graph.json").read_text(encoding="utf-8"))
    schema["@graph"].append({"@type": "Article", "author": None})
    (null_pack / "schema_graph.json").write_text(json.dumps(schema), encoding="utf-8")
    res_null = vr.check_pack_validation(null_pack)
    assert res_null["passed"] is False
    assert res_null["schema_null_values"] == 1

    # 3) Failed html_audit_report.json
    audit_fail_pack = tmp_path / "audit_fail_pack"
    _write_synthetic_pack(audit_fail_pack)
    (audit_fail_pack / "html_audit_report.json").write_text(
        json.dumps({"passed": False, "issues": ["missing h1"]}),
        encoding="utf-8",
    )
    res_audit = vr.check_pack_validation(audit_fail_pack)
    assert res_audit["passed"] is False
    assert res_audit["html_audit_passed"] is False

    # 4) Wrong FAQ count and unfilled active xlsx cell
    bad_faq_xlsx_pack = tmp_path / "bad_faq_xlsx_pack"
    _write_synthetic_pack(bad_faq_xlsx_pack)
    faqs = json.loads((bad_faq_xlsx_pack / "faq_10_deep.json").read_text(encoding="utf-8"))
    (bad_faq_xlsx_pack / "faq_10_deep.json").write_text(json.dumps(faqs[:9]), encoding="utf-8")
    headers = list(ACTIVE_FIELD_ORDER) + ["html_audit_score", "publish_status", "pipeline_status"]
    row = [f"val-{i}" for i in range(60)] + ["98", "AWAITING_HUMAN_REVIEW", "PASS"]
    row[3] = ""
    (bad_faq_xlsx_pack / "webpage_63col.xlsx").write_bytes(export_xlsx_bytes(headers, [row]))
    res_bad = vr.check_pack_validation(bad_faq_xlsx_pack)
    assert res_bad["passed"] is False
    assert res_bad["faq_count"] == 9
    assert res_bad["xlsx_active_filled"] == 59
    assert ACTIVE_FIELD_ORDER[3] in res_bad["xlsx_empty_active_columns"]


def test_prompt_domain_agnostic_pass_and_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    nodes_dir = tmp_path / "nodes"
    _write_synthetic_nodes(nodes_dir)
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)

    # 1) Clean policy with agnostic prompt_overlay / system_overlay / defaults -> PASS
    clean_policy_path = tmp_path / "policy_clean.json"
    _write_synthetic_policy(clean_policy_path)
    clean_data = json.loads(clean_policy_path.read_text(encoding="utf-8"))
    clean_data["defaults"]["system_overlay"] = "Ground all claims strictly in the supplied brief and Site-DNA."
    clean_data["defaults"]["prompt_overlay"] = "Follow the archetype structure and neutral practitioner tone."
    clean_data["columns"]["L1-905"]["prompt_overlay"] = "Infer vertical, compliance guardrails, and buyer personas from the brief."
    clean_data["columns"]["L4-301"]["system_overlay"] = "Use only verified facts from upstream context."
    clean_policy_path.write_text(json.dumps(clean_data), encoding="utf-8")

    rc_pass = vr.main(
        [
            "--policy",
            str(clean_policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--no-secret-manager",
            "--json",
        ]
    )
    pass_out = json.loads(capsys.readouterr().out)
    assert rc_pass == 0
    assert pass_out["passed"] is True
    assert pass_out["checks"]["prompt_domain_agnostic"]["passed"] is True
    assert pass_out["checks"]["prompt_domain_agnostic"]["offenders"] == []

    # 2) Policy with hardcoded domain-bleed phrases in defaults, system_overlay, and prompt_overlay -> FAIL
    dirty_policy_path = tmp_path / "policy_dirty.json"
    dirty_data = json.loads(clean_policy_path.read_text(encoding="utf-8"))
    dirty_data["defaults"]["system_overlay"] = "Follow the statutory workflow and Tier 1 guidance."
    dirty_data["columns"]["L1-905"]["prompt_overlay"] = (
        "Reflect JCT and HGCRA rules, NEC4 contracts, adjudicator timelines, "
        "pay less notice, three fee tiers, free confidential initial enquiry, and written fee proposal."
    )
    dirty_data["columns"]["L4-301"]["system_overlay"] = "Cover NEC3 adjudication steps."
    dirty_policy_path.write_text(json.dumps(dirty_data), encoding="utf-8")

    rc_fail_md = vr.main(
        [
            "--policy",
            str(dirty_policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--no-secret-manager",
        ]
    )
    fail_md = capsys.readouterr().out
    assert rc_fail_md == 1
    assert "## Prompt Domain-Agnostic Offenders" in fail_md
    assert "`defaults`" in fail_md
    assert "`L1-905`" in fail_md
    assert "`L4-301`" in fail_md

    res_dirty = vr.check_prompt_domain_agnostic(dirty_policy_path)
    assert res_dirty["passed"] is False
    by_fid = {o["field_id"]: [m.lower() for m in o["matches"]] for o in res_dirty["offenders"]}
    assert set(by_fid) == {"defaults", "L1-905", "L4-301"}
    assert "statutory workflow" in by_fid["defaults"]
    assert "tier 1" in by_fid["defaults"]
    for expected in (
        "jct",
        "hgcra",
        "nec4",
        "adjudicator",
        "pay less notice",
        "three fee tiers",
        "free confidential initial enquiry",
        "written fee proposal",
    ):
        assert expected in by_fid["L1-905"]
    assert "nec3" in by_fid["L4-301"]
    assert "adjudication" in by_fid["L4-301"]

    # 3) Missing policy file -> FAIL
    res_missing = vr.check_prompt_domain_agnostic(tmp_path / "does_not_exist.json")
    assert res_missing["passed"] is False
    assert res_missing["offenders"][0]["field_id"] == "<file>"


def _write_synthetic_e2e_report(report_path: Path, **overrides: Any) -> None:
    payload: dict[str, Any] = {
        "all_passed": True,
        "columns_filled": 60,
        "empty_columns": [],
        "l6_501": {"status": "PASS", "audit_verdict": "PASS"},
        "html_audit": {"passed": True, "score_0_100": 100},
        "l6_502": {
            "status": "OK",
            "publish_status": "AWAITING_HUMAN_REVIEW",
            "gate_findings": [],
        },
    }
    payload.update(overrides)
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def test_e2e_report_pass_and_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    nodes_dir = tmp_path / "nodes"
    _write_synthetic_nodes(nodes_dir)
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    # 1) Valid report -> PASS
    good_report = tmp_path / "good_report.json"
    _write_synthetic_e2e_report(good_report)

    rc_pass = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--report-json",
            str(good_report),
            "--no-secret-manager",
            "--json",
        ]
    )
    pass_json = json.loads(capsys.readouterr().out)
    assert rc_pass == 0
    assert pass_json["passed"] is True
    assert "e2e_report" in pass_json["enabled_checks"]
    assert pass_json["checks"]["e2e_report"]["passed"] is True
    assert pass_json["checks"]["e2e_report"]["failures"] == []

    # 2) Failing report (all 6 criteria violated) -> FAIL with exact reasons in JSON & Markdown
    bad_report = tmp_path / "bad_report.json"
    _write_synthetic_e2e_report(
        bad_report,
        all_passed=False,
        columns_filled=59,
        empty_columns=["L4-901"],
        l6_501={"status": "FAIL", "audit_verdict": "FAIL"},
        html_audit={"passed": False},
        l6_502={
            "status": "OK",
            "publish_status": "BLOCKED",
            "gate_findings": ["L6-501.factual_statutory_and_boilerplate_clean: repetition"],
        },
    )

    rc_fail_md = vr.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--nodes-dir",
            str(nodes_dir),
            "--report-json",
            str(bad_report),
            "--no-secret-manager",
        ]
    )
    fail_md = capsys.readouterr().out
    assert rc_fail_md == 1
    assert "## E2E Report Failures" in fail_md
    assert "all_passed=False" in fail_md
    assert "columns_filled=59" in fail_md
    assert "empty_columns=['L4-901']" in fail_md
    assert "l6_501.audit_verdict='FAIL'" in fail_md
    assert "html_audit.passed=False" in fail_md
    assert "l6_502.publish_status='BLOCKED'" in fail_md
    assert "l6_502.gate_findings=" in fail_md

    res_bad = vr.check_e2e_report(bad_report)
    assert res_bad["passed"] is False
    assert len(res_bad["failures"]) == 7

    # 3) Missing / invalid report file -> FAIL
    res_missing = vr.check_e2e_report(tmp_path / "missing_report.json")
    assert res_missing["passed"] is False
    assert any("does not exist" in msg for msg in res_missing["failures"])

    invalid_report = tmp_path / "invalid_report.json"
    invalid_report.write_text("{not-json", encoding="utf-8")
    res_invalid = vr.check_e2e_report(invalid_report)
    assert res_invalid["passed"] is False
    assert any("invalid report JSON" in msg for msg in res_invalid["failures"])
