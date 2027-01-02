"""Unit & CLI tests for stdlib-only langflow_seo_app.policy_scorecard."""
from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import urllib.error
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app import policy_scorecard as ps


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
                        "node": {"template": {"field_id": {"value": "L1-905"}, "is_deterministic": {"value": False}}},
                    },
                },
            ]
        },
    }
    flow2 = {
        "metadata": {
            "flow_id": "02_synthetic_writing",
            "active_field_ids": ["L4-301", "L4-302", "L4-901"],
        },
        "data": {
            "nodes": [
                {
                    "id": "L4_301",
                    "data": {
                        "type": "ColumnLLMNode",
                        "node": {"template": {"field_id": {"value": "L4-301"}, "is_deterministic": {"value": False}}},
                    },
                },
                {
                    "id": "L4_302",
                    "data": {
                        "type": "ColumnLLMNode",
                        "node": {"template": {"field_id": {"value": "L4-302"}, "is_deterministic": {"value": False}}},
                    },
                },
                {
                    "id": "L4_901",
                    "data": {
                        "type": "ColumnLLMNode",
                        "node": {"template": {"field_id": {"value": "L4-901"}, "is_deterministic": {"value": False}}},
                    },
                },
            ]
        },
    }
    (flows_dir / "01_synthetic_intake.json").write_text(json.dumps(flow1), encoding="utf-8")
    (flows_dir / "02_synthetic_writing.json").write_text(json.dumps(flow2), encoding="utf-8")


def _write_synthetic_policy(policy_path: Path) -> None:
    policy = {
        "version": 1,
        "updated_at": "2027-01-02T00:00:00Z",
        "defaults": {"model_id": "deepseek-chat", "score": 0.0},
        "columns": {
            "L1-905": {
                "model_id": "deepseek-reasoner",
                "fallback_model": "deepseek-chat",
                "prompt_variant": "field_tailored_v3",
                "score": 0.85,
            },
            "L4-301": {
                "model_id": "deepseek-chat",
                "fallback_model": "deepseek-reasoner",
                "prompt_variant": "domain_precision_v2",
                "score": 0.91,
            },
            "L4-302": {
                "model_id": "deepseek-chat",
                "fallback_model": "deepseek-reasoner",
                "prompt_variant": "editorial_precision",
                "score": 0.62,
            },
            "L4-901": {
                "model_id": "deepseek-reasoner",
                "fallback_model": "deepseek-chat",
                "prompt_variant": "baseline",
                "score": 0.0,
                "disqualified": True,
            },
        },
    }
    policy_path.write_text(json.dumps(policy), encoding="utf-8")


def test_real_policy_and_flows_offline_scorecard(capsys: pytest.CaptureFixture[str]) -> None:
    policy_raw = json.loads(
        (REPO_ROOT / "langflow_seo_app" / "config" / "optimal_routing_policy.json").read_text(encoding="utf-8")
    )
    cols = policy_raw.get("columns", {})
    expected_promoted = len(cols)
    scored = sorted((float(v["score"]), k) for k, v in cols.items())
    expected_min, expected_min_field = scored[0]
    expected_max, expected_max_field = scored[-1]
    expected_disq = sum(1 for v in cols.values() if v.get("disqualified"))

    sc = ps.build_scorecard()

    assert sc["policy_status"] == "ok"
    assert sc["total_columns"] == 60
    assert sc["total_llm_columns"] == 44
    assert sc["promoted_count"] == expected_promoted
    assert sc["promoted_count"] >= 27
    assert sc["unpromoted_count"] == 60 - expected_promoted
    assert sc["unpromoted_llm_count"] == 44 - expected_promoted
    assert sc["coverage_pct"] == pytest.approx(round(expected_promoted / 60 * 100.0, 2))
    assert sc["disqualified_count"] == expected_disq
    assert sc["disqualified_count"] == 0
    assert sc["gate_passed"] is True
    assert sc["langfuse_sync"] is None

    assert sum(sc["model_split"].values()) == expected_promoted
    assert sum(sc["variant_split"].values()) == expected_promoted
    assert sc["score_stats"]["min"] == pytest.approx(expected_min)
    assert sc["score_stats"]["min_field"] == expected_min_field
    assert sc["score_stats"]["max"] == pytest.approx(expected_max)
    assert sc["score_stats"]["max_field"] == expected_max_field
    assert 0.60 < sc["score_stats"]["mean"] < 0.90

    per_flow = sc["per_flow"]
    assert len(per_flow) == 10
    assert sum(f["total_columns"] for f in per_flow) == 60
    assert sum(f["total_llm_columns"] for f in per_flow) == 44
    assert sum(f["promoted"] for f in per_flow) == expected_promoted
    for row in per_flow:
        assert set(row.keys()) == {
            "flow_key",
            "total_llm_columns",
            "total_columns",
            "promoted",
            "unpromoted_fields",
            "mean_score",
        }
        assert row["promoted"] + len(row["unpromoted_fields"]) == row["total_llm_columns"]

    # CLI Markdown output
    rc_md = ps.main([])
    assert rc_md == 0
    md_out = capsys.readouterr().out
    assert "# Routing Policy Scorecard" in md_out
    assert "## Per-Flow Breakdown" in md_out
    assert "01_preparation_intake_and_dna" in md_out
    assert "10_expansion_and_repurposing" in md_out

    # CLI deterministic JSON output
    rc_json_1 = ps.main(["--json"])
    out_1 = capsys.readouterr().out
    rc_json_2 = ps.main(["--json"])
    out_2 = capsys.readouterr().out
    assert rc_json_1 == 0 and rc_json_2 == 0
    assert out_1 == out_2
    parsed = json.loads(out_1)
    assert parsed["total_columns"] == 60
    assert parsed["promoted_count"] == expected_promoted


def test_synthetic_fixture_and_missing_empty_policies(tmp_path: Path) -> None:
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    sc = ps.build_scorecard(policy_path=policy_path, flows_dir=flows_dir)
    assert sc["total_columns"] == 6
    assert sc["total_llm_columns"] == 4
    assert sc["promoted_count"] == 3
    assert sc["disqualified_count"] == 1
    assert sc["coverage_pct"] == 50.0
    assert sc["unpromoted_count"] == 3
    assert sc["unpromoted_llm_count"] == 1
    assert sc["model_split"] == {"deepseek-chat": 2, "deepseek-reasoner": 1}
    assert sc["variant_split"] == {
        "domain_precision_v2": 1,
        "editorial_precision": 1,
        "field_tailored_v3": 1,
    }
    assert sc["score_stats"] == {
        "mean": round((0.85 + 0.91 + 0.62) / 3, 4),
        "min": 0.62,
        "max": 0.91,
        "min_field": "L4-302",
        "max_field": "L4-301",
    }
    assert sc["per_flow"] == [
        {
            "flow_key": "01_synthetic_intake",
            "total_llm_columns": 1,
            "total_columns": 3,
            "promoted": 1,
            "unpromoted_fields": [],
            "mean_score": 0.85,
        },
        {
            "flow_key": "02_synthetic_writing",
            "total_llm_columns": 3,
            "total_columns": 3,
            "promoted": 2,
            "unpromoted_fields": ["L4-901"],
            "mean_score": 0.765,
        },
    ]

    # Missing policy
    missing_sc = ps.build_scorecard(policy_path=tmp_path / "does_not_exist.json", flows_dir=flows_dir)
    assert missing_sc["policy_status"] == "missing"
    assert missing_sc["promoted_count"] == 0
    assert missing_sc["total_columns"] == 6
    assert missing_sc["coverage_pct"] == 0.0
    assert missing_sc["score_stats"] == {"mean": 0.0, "min": 0.0, "max": 0.0, "min_field": None, "max_field": None}
    assert missing_sc["gate_passed"] is True

    # Empty policy file
    empty_path = tmp_path / "empty.json"
    empty_path.write_text("", encoding="utf-8")
    empty_sc = ps.build_scorecard(policy_path=empty_path, flows_dir=flows_dir)
    assert empty_sc["policy_status"] == "empty"
    assert empty_sc["promoted_count"] == 0
    assert empty_sc["unpromoted_count"] == 6


def test_min_score_gate_pass_and_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    rc_pass = ps.main(["--policy", str(policy_path), "--flows-dir", str(flows_dir), "--min-score", "0.60", "--json"])
    pass_data = json.loads(capsys.readouterr().out)
    assert rc_pass == 0
    assert pass_data["gate_passed"] is True
    assert pass_data["below_min_score"] == []

    rc_fail = ps.main(["--policy", str(policy_path), "--flows-dir", str(flows_dir), "--min-score", "0.88", "--json"])
    fail_data = json.loads(capsys.readouterr().out)
    assert rc_fail == 1
    assert fail_data["gate_passed"] is False
    assert [item["field_id"] for item in fail_data["below_min_score"]] == ["L1-905", "L4-302"]
    assert [item["score"] for item in fail_data["below_min_score"]] == [0.85, 0.62]


def test_check_langfuse_missing_credentials_graceful(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _clear_langfuse_env(monkeypatch)
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("HTTP call must not be made without credentials")

    def _no_gcloud(*args: Any, **kwargs: Any) -> Any:
        raise FileNotFoundError("gcloud not installed")

    monkeypatch.setattr("subprocess.check_output", _no_gcloud)
    monkeypatch.setattr("urllib.request.urlopen", _boom)

    rc = ps.main(["--policy", str(policy_path), "--flows-dir", str(flows_dir), "--check-langfuse", "--json"])
    out = capsys.readouterr().out
    assert rc == 0
    data = json.loads(out)
    assert data["langfuse_sync"] == {
        "status": "skipped_no_credentials",
        "checked_count": 0,
        "synced_count": 0,
        "missing_count": 0,
        "error_count": 0,
        "fields": {},
    }


def test_check_langfuse_http_200_404_500_and_zero_secret_leakage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _clear_langfuse_env(monkeypatch)
    pk = "pk-lf-super-public-999"
    sk = "sk-lf-super-secret-token-xyz"
    monkeypatch.setenv("LANGFUSE_HOST", "https://langfuse.example.test/")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", pk)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", sk)

    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    expected_auth = "Basic " + base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
    seen_requests: list[tuple[str, str | None]] = []

    def _fake_urlopen(req: Any, timeout: int = 10) -> _FakeHTTPResponse:
        seen_requests.append((req.full_url, req.headers.get("Authorization")))
        if "seo-L1-905" in req.full_url:
            return _FakeHTTPResponse(200, {"name": "seo-L1-905", "version": 4, "prompt": "Production prompt"})
        if "seo-L4-301" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", hdrs=None, fp=io.BytesIO(b"{}"))
        raise urllib.error.HTTPError(req.full_url, 500, "Server Error", hdrs=None, fp=io.BytesIO(b"err"))

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    rc_json = ps.main(["--policy", str(policy_path), "--flows-dir", str(flows_dir), "--check-langfuse", "--json"])
    json_out = capsys.readouterr().out
    assert rc_json == 0

    rc_md = ps.main(["--policy", str(policy_path), "--flows-dir", str(flows_dir), "--check-langfuse"])
    md_out = capsys.readouterr().out
    assert rc_md == 0

    # Verify exact endpoints & Basic auth header
    assert [u for u, _ in seen_requests[:3]] == [
        "https://langfuse.example.test/api/public/v2/prompts/seo-L1-905?label=production",
        "https://langfuse.example.test/api/public/v2/prompts/seo-L4-301?label=production",
        "https://langfuse.example.test/api/public/v2/prompts/seo-L4-302?label=production",
    ]
    assert all(auth == expected_auth for _, auth in seen_requests)

    data = json.loads(json_out)
    lf = data["langfuse_sync"]
    assert lf["status"] == "partial"
    assert lf["checked_count"] == 3
    assert lf["synced_count"] == 1
    assert lf["missing_count"] == 1
    assert lf["error_count"] == 1
    assert lf["fields"]["L1-905"] == {"http_status": 200, "version": 4, "synced": True}
    assert lf["fields"]["L4-301"] == {"http_status": 404, "version": None, "synced": False}
    assert lf["fields"]["L4-302"] == {"http_status": 500, "version": None, "synced": False}

    # Zero secret leakage in JSON or Markdown output
    b64_token = base64.b64encode(f"{pk}:{sk}".encode("utf-8")).decode("ascii")
    for text in (json_out, md_out):
        assert pk not in text
        assert sk not in text
        assert b64_token not in text
        assert "Authorization" not in text


def test_check_langfuse_secret_manager_auto_hydration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _clear_langfuse_env(monkeypatch)
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    fake_host = "https://sm-langfuse.example.test/"
    fake_pk = "pk-lf-sm-public-111"
    fake_sk = "sk-lf-sm-secret-222"
    secret_values = {
        "SEO_LANGFUSE_HOST": fake_host + "\n",
        "SEO_LANGFUSE_PUBLIC_KEY": fake_pk + "\n",
        "SEO_LANGFUSE_SECRET_KEY": fake_sk + "\n",
    }
    gcloud_calls: list[tuple[list[str], dict[str, Any]]] = []

    monkeypatch.setattr("shutil.which", lambda name: r"C:\SDK\gcloud.cmd" if name == "gcloud.cmd" else None)

    def _fake_check_output(cmd: list[str], **kwargs: Any) -> str:
        gcloud_calls.append((list(cmd), dict(kwargs)))
        for arg in cmd:
            if arg.startswith("--secret="):
                secret_name = arg.split("=", 1)[1]
                return secret_values[secret_name]
        raise AssertionError(f"Unexpected gcloud args: {cmd}")

    expected_auth = "Basic " + base64.b64encode(f"{fake_pk}:{fake_sk}".encode("utf-8")).decode("ascii")
    seen_requests: list[tuple[str, str | None]] = []

    def _fake_urlopen(req: Any, timeout: int = 10) -> _FakeHTTPResponse:
        seen_requests.append((req.full_url, req.headers.get("Authorization")))
        return _FakeHTTPResponse(200, {"name": "prompt", "version": 7, "prompt": "Prod prompt"})

    monkeypatch.setattr("subprocess.check_output", _fake_check_output)
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    rc_json = ps.main(["--policy", str(policy_path), "--flows-dir", str(flows_dir), "--check-langfuse", "--json"])
    json_out = capsys.readouterr().out
    assert rc_json == 0

    rc_md = ps.main(["--policy", str(policy_path), "--flows-dir", str(flows_dir), "--check-langfuse"])
    md_out = capsys.readouterr().out
    assert rc_md == 0

    # Verify gcloud calls, project, attribution env var, and in-memory-only behavior
    assert len(gcloud_calls) == 6  # 3 secrets per invocation x 2 invocations
    for cmd, kwargs in gcloud_calls:
        assert cmd[0] == r"C:\SDK\gcloud.cmd"
        assert cmd[1:5] == ["secrets", "versions", "access", "latest"]
        assert "--project=leadenrich-a2b9d" in cmd
        assert "--quiet" in cmd
        assert kwargs.get("text") is True
        assert kwargs.get("stderr") == subprocess.DEVNULL
        assert (
            kwargs["env"]["CLOUDSDK_METRICS_REQUEST_ATTRIBUTION"]
            == "agent-skills/1.0 (skill:gcloud; plugin:google-cloud-developer)"
        )

    assert [u for u, _ in seen_requests[:3]] == [
        "https://sm-langfuse.example.test/api/public/v2/prompts/seo-L1-905?label=production",
        "https://sm-langfuse.example.test/api/public/v2/prompts/seo-L4-301?label=production",
        "https://sm-langfuse.example.test/api/public/v2/prompts/seo-L4-302?label=production",
    ]
    assert all(auth == expected_auth for _, auth in seen_requests)

    # Secrets must stay in-memory only and never mutate os.environ
    for env_key in ("SEO_LANGFUSE_HOST", "SEO_LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_SECRET_KEY"):
        assert env_key not in os.environ

    data = json.loads(json_out)
    lf = data["langfuse_sync"]
    assert lf["status"] == "ok"
    assert lf["checked_count"] == 3
    assert lf["synced_count"] == 3
    assert lf["missing_count"] == 0
    assert lf["error_count"] == 0

    b64_token = base64.b64encode(f"{fake_pk}:{fake_sk}".encode("utf-8")).decode("ascii")
    for text in (json_out, md_out, json.dumps(data)):
        assert fake_pk not in text
        assert fake_sk not in text
        assert b64_token not in text
        assert "Authorization" not in text


def test_check_langfuse_skips_gcloud_when_env_vars_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_langfuse_env(monkeypatch)
    monkeypatch.setenv("SEO_LANGFUSE_HOST", "https://env-langfuse.example.test")
    monkeypatch.setenv("SEO_LANGFUSE_PUBLIC_KEY", "pk-lf-env-123")
    monkeypatch.setenv("SEO_LANGFUSE_SECRET_KEY", "sk-lf-env-456")

    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    def _no_gcloud(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("gcloud must not be called when env vars are already set")

    monkeypatch.setattr("subprocess.check_output", _no_gcloud)
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=10: _FakeHTTPResponse(200, {"version": 2, "prompt": "ok"}),
    )

    sc = ps.build_scorecard(policy_path=policy_path, flows_dir=flows_dir, check_langfuse=True)
    assert sc["langfuse_sync"]["status"] == "ok"
    assert sc["langfuse_sync"]["synced_count"] == 3


def test_check_langfuse_no_secret_manager_skips_gcloud(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _clear_langfuse_env(monkeypatch)
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    def _no_gcloud(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("gcloud must not be called when --no-secret-manager is set")

    def _no_http(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("HTTP call must not be made without credentials")

    monkeypatch.setattr("subprocess.check_output", _no_gcloud)
    monkeypatch.setattr("urllib.request.urlopen", _no_http)

    rc = ps.main(
        [
            "--policy",
            str(policy_path),
            "--flows-dir",
            str(flows_dir),
            "--check-langfuse",
            "--no-secret-manager",
            "--json",
        ]
    )
    assert rc == 0
    cli_data = json.loads(capsys.readouterr().out)
    assert cli_data["langfuse_sync"]["status"] == "skipped_no_credentials"

    sc = ps.build_scorecard(
        policy_path=policy_path,
        flows_dir=flows_dir,
        check_langfuse=True,
        allow_secret_manager=False,
    )
    assert sc["langfuse_sync"]["status"] == "skipped_no_credentials"


@pytest.mark.parametrize(
    "exc",
    [
        FileNotFoundError("gcloud not found"),
        subprocess.CalledProcessError(1, "gcloud", output="sensitive-stderr-token"),
    ],
)
def test_check_langfuse_gcloud_errors_fallback_gracefully(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    exc: Exception,
) -> None:
    _clear_langfuse_env(monkeypatch)
    flows_dir = tmp_path / "flows"
    _write_synthetic_flows(flows_dir)
    policy_path = tmp_path / "policy.json"
    _write_synthetic_policy(policy_path)

    def _fail_gcloud(*args: Any, **kwargs: Any) -> Any:
        raise exc

    def _no_http(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("HTTP call must not be made when gcloud fails")

    monkeypatch.setattr("subprocess.check_output", _fail_gcloud)
    monkeypatch.setattr("urllib.request.urlopen", _no_http)

    rc_json = ps.main(["--policy", str(policy_path), "--flows-dir", str(flows_dir), "--check-langfuse", "--json"])
    json_out = capsys.readouterr().out
    assert rc_json == 0

    rc_md = ps.main(["--policy", str(policy_path), "--flows-dir", str(flows_dir), "--check-langfuse"])
    md_out = capsys.readouterr().out
    assert rc_md == 0

    data = json.loads(json_out)
    assert data["langfuse_sync"] == {
        "status": "skipped_no_credentials",
        "checked_count": 0,
        "synced_count": 0,
        "missing_count": 0,
        "error_count": 0,
        "fields": {},
    }
    for text in (json_out, md_out):
        assert "sensitive-stderr-token" not in text
        assert "Authorization" not in text
