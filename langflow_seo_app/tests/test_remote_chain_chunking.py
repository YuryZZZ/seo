"""Unit tests for remote chain timeouts, transient hop retries, telemetry diffs, and 7-file pack validation."""
from __future__ import annotations

import base64
import inspect
import io
import json
import sys
import urllib.error
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app import run_flows
from langflow_seo_app import run_remote_langflow_chain as rchain
from langflow_seo_app.shared.column_registry import ACTIVE_FIELD_ORDER, FLOW_SPECS
from langflow_seo_app.shared.excel_exporter import export_xlsx_bytes


def _http_error(code: int, url: str = "https://langflow-v2.example.run.app/api/v1/run/f1") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, f"HTTP {code}", hdrs=None, fp=io.BytesIO(b"err"))  # type: ignore[arg-type]


def _build_valid_pack(tmp_path: Path) -> tuple[dict[str, Any], Path]:
    """Run all 10 flows locally (dry-run) and export a valid 7-file pack."""
    state: dict[str, Any] = {
        "intake_overrides": {**rchain.DEFAULT_BRIEF_TWEAKS, "dry_run": True},
        "dry_run": True,
        "use_langfuse_prompts": False,
        "prompt_sources": {},
    }
    for sp in FLOW_SPECS:
        state = run_flows.execute_flow(rchain.FLOWS_DIR / f"{sp['flow_id']}.json", state, live=False)
    pack_dir = tmp_path / "valid_pack"
    rchain.export_remote_deliverable_pack(state, pack_dir)
    return state, pack_dir


def test_default_timeout_is_900_in_api_and_cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sig_default = inspect.signature(rchain.run_remote_chain).parameters["timeout_s"].default
    assert sig_default == 900
    assert rchain.DEFAULT_TIMEOUT_S == 900

    captured: dict[str, Any] = {}

    def _fake_run_remote_chain(**kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {"all_passed": True}

    monkeypatch.setattr(rchain, "run_remote_chain", _fake_run_remote_chain)
    monkeypatch.setattr(sys, "argv", ["run_remote_langflow_chain.py", "--output", str(tmp_path / "report.json")])
    assert rchain.main() == 0
    assert captured["timeout_s"] == 900


def test_run_hop_with_retry_handles_transient_504_and_never_retries_4xx(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rchain.time, "sleep", lambda _s: None)

    # 1) Transient HTTP 504 on attempt 1 -> succeeds on attempt 2 (attempts == 2)
    calls_504 = {"n": 0}

    def _req_504(
        url: str,
        method: str,
        hdrs: dict[str, str],
        payload: dict[str, Any] | None = None,
        timeout_s: int = 900,
    ) -> dict[str, Any]:
        calls_504["n"] += 1
        assert method == "POST"
        assert timeout_s == 900
        if calls_504["n"] == 1:
            raise _http_error(504, url)
        return {"outputs": [], "ok": True}

    monkeypatch.setattr(rchain, "_req", _req_504)
    resp, attempts = rchain._run_hop_with_retry("https://langflow-v2.example.run.app/api/v1/run/f1", {}, {"input_value": "x"})
    assert resp == {"outputs": [], "ok": True}
    assert attempts == 2
    assert calls_504["n"] == 2

    # 2) Transient URLError and TimeoutError also retry cleanly
    for transient_exc in (urllib.error.URLError("reset"), TimeoutError("timed out")):
        calls_t = {"n": 0}

        def _req_transient(
            url: str,
            method: str,
            hdrs: dict[str, str],
            payload: dict[str, Any] | None = None,
            timeout_s: int = 900,
            _exc: BaseException = transient_exc,
            _calls: dict[str, int] = calls_t,
        ) -> dict[str, Any]:
            _calls["n"] += 1
            if _calls["n"] <= 2:
                raise _exc
            return {"recovered": True}

        monkeypatch.setattr(rchain, "_req", _req_transient)
        resp_t, attempts_t = rchain._run_hop_with_retry("https://langflow-v2.example.run.app/api/v1/run/f2", {}, {})
        assert resp_t == {"recovered": True}
        assert attempts_t == 3

    # 3) Non-retryable HTTP 400 (and 401/403/404) must raise immediately on attempt 1
    for fatal_code in (400, 401, 403, 404):
        calls_fatal = {"n": 0}

        def _req_fatal(
            url: str,
            method: str,
            hdrs: dict[str, str],
            payload: dict[str, Any] | None = None,
            timeout_s: int = 900,
            _code: int = fatal_code,
            _calls: dict[str, int] = calls_fatal,
        ) -> dict[str, Any]:
            _calls["n"] += 1
            raise _http_error(_code, url)

        monkeypatch.setattr(rchain, "_req", _req_fatal)
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            rchain._run_hop_with_retry("https://langflow-v2.example.run.app/api/v1/run/f3", {}, {})
        assert exc_info.value.code == fatal_code
        assert calls_fatal["n"] == 1


def test_per_hop_telemetry_models_and_prompt_sources_in_mocked_chain(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(rchain.time, "sleep", lambda _s: None)
    monkeypatch.setattr(rchain, "_headers", lambda _base: {"Content-Type": "application/json", "Authorization": "Bearer fake"})

    flow_id_to_key = {f"uuid-{sp['flow_id']}": str(sp["flow_id"]) for sp in FLOW_SPECS}
    hop3_calls = {"n": 0}

    def _fake_req(
        url: str,
        method: str,
        hdrs: dict[str, str],
        payload: dict[str, Any] | None = None,
        timeout_s: int = 900,
    ) -> Any:
        if method == "POST" and url.endswith("/api/v1/api_key/"):
            return {"id": "k-1", "api_key": "lf-test-key"}
        if method == "DELETE" and url.endswith("/api/v1/api_key/k-1"):
            return {}
        if method == "GET" and "/api/v1/flows/" in url:
            return {
                "flows": [
                    {"id": f"uuid-{sp['flow_id']}", "name": rchain.resolve_flow_endpoints(str(sp["flow_id"]))["flow_title"]}
                    for sp in FLOW_SPECS
                ]
            }
        if method == "POST" and "/api/v1/run/" in url:
            assert timeout_s == 900
            fid = url.split("/api/v1/run/")[1].split("?")[0]
            fkey = flow_id_to_key[fid]
            ep = rchain.resolve_flow_endpoints(fkey)
            assert payload is not None
            tweaks = payload["tweaks"][ep["entry_node"]]
            if fkey == "01_preparation_intake_and_dna":
                st = run_flows.execute_flow(rchain.FLOWS_DIR / f"{fkey}.json", {"intake_overrides": tweaks, "dry_run": True}, live=False)
            else:
                raw_usj = tweaks["upstream_state_json"]
                assert raw_usj.startswith("b64:")
                upstream = json.loads(base64.b64decode(raw_usj[4:]).decode("utf-8"))
                if fkey == "03_planning_outline_hero_offer":
                    hop3_calls["n"] += 1
                    if hop3_calls["n"] == 1:
                        raise _http_error(503, url)
                st = run_flows.execute_flow(rchain.FLOWS_DIR / f"{fkey}.json", upstream, live=False)

            # Inject realistic prompt_sources per flow field to verify per-hop diff + top-level summary
            ps = dict(st.get("prompt_sources") or {})
            sp = next(item for item in FLOW_SPECS if item["flow_id"] == fkey)
            for col_id in sp["field_ids"]:
                ps[col_id] = "langfuse" if fkey.startswith("02_") else "local_node"
            st["prompt_sources"] = ps
            return {"outputs": [{"outputs": [{"results": {"result": {"data": st}}}]}]}
        raise AssertionError(f"Unexpected HTTP call: {method} {url}")

    monkeypatch.setattr(rchain, "_req", _fake_req)
    out_file = tmp_path / "report.json"
    rep = rchain.run_remote_chain(base_url="https://langflow-v2.example.run.app", live=False, output_path=out_file)

    assert rep["all_passed"] is True
    assert rep["pack_validation"]["passed"] is True
    assert len(rep["flows"]) == 10

    # Hop 3 retried once on 503 -> attempts == 2; all other hops -> attempts == 1
    assert rep["flows"][2]["flow_key"] == "03_planning_outline_hero_offer"
    assert rep["flows"][2]["attempts"] == 2
    assert all(f["attempts"] == 1 for i, f in enumerate(rep["flows"]) if i != 2)

    # Verify per-hop diffs are disjoint across flows and accurately reflect model_used / prompt_sources added per hop
    seen_model_fields: set[str] = set()
    seen_prompt_fields: set[str] = set()
    for flow_rep, sp in zip(rep["flows"], FLOW_SPECS):
        expected_fids = set(sp["field_ids"])
        assert set(flow_rep["prompt_sources_added"].keys()) == expected_fids
        assert not (seen_model_fields & set(flow_rep["models_added"].keys()))
        assert not (seen_prompt_fields & set(flow_rep["prompt_sources_added"].keys()))
        seen_model_fields.update(flow_rep["models_added"].keys())
        seen_prompt_fields.update(flow_rep["prompt_sources_added"].keys())

    assert set(rep["flows"][0]["models_added"].keys()) == {"L1-902", "L1-005", "L1-905"}
    assert set(rep["flows"][1]["models_added"].keys()) == set(FLOW_SPECS[1]["field_ids"])
    assert sorted({m for f in rep["flows"] for m in f["models_added"].values()}) == rep["models_used"]

    # Verify Flow 02 recorded langfuse prompt_sources_added and top-level report.json summarizes all 60
    assert all(v == "langfuse" for v in rep["flows"][1]["prompt_sources_added"].values())
    disk_report = json.loads(out_file.read_text(encoding="utf-8"))
    assert len(disk_report["prompt_sources"]) == 60
    assert disk_report["prompt_sources"]["L2-101"] == "langfuse"
    assert disk_report["prompt_sources"]["L4-301"] == "local_node"
    assert disk_report["prompt_source_counts"]["langfuse"] == len(FLOW_SPECS[1]["field_ids"])


def test_validate_remote_pack_passes_and_flags_all_defects(tmp_path: Path) -> None:
    _state, valid_dir = _build_valid_pack(tmp_path)
    ok = rchain.validate_remote_pack(valid_dir)
    assert ok["passed"] is True
    assert ok["missing_files"] == []
    assert ok["empty_files"] == []
    assert ok["xlsx_rows"] == 2
    assert ok["xlsx_cols"] == [63, 63]
    assert ok["xlsx_active_filled"] == 60
    assert ok["faq_count"] == 10
    assert ok["schema_null_values"] == 0
    assert ok["issues"] == []

    # 1) Missing file
    missing_dir = tmp_path / "missing_pack"
    missing_dir.mkdir()
    for p in valid_dir.iterdir():
        if p.name != "article.md":
            (missing_dir / p.name).write_bytes(p.read_bytes())
    res_missing = rchain.validate_remote_pack(missing_dir)
    assert res_missing["passed"] is False
    assert res_missing["missing_files"] == ["article.md"]

    # 2) Empty file
    empty_dir = tmp_path / "empty_pack"
    empty_dir.mkdir()
    for p in valid_dir.iterdir():
        (empty_dir / p.name).write_bytes(b"" if p.name == "article.html" else p.read_bytes())
    res_empty = rchain.validate_remote_pack(empty_dir)
    assert res_empty["passed"] is False
    assert res_empty["empty_files"] == ["article.html"]

    # 3) Empty active column cell in webpage_63col.xlsx (row 2[:60])
    bad_xlsx_dir = tmp_path / "bad_xlsx_pack"
    bad_xlsx_dir.mkdir()
    for p in valid_dir.iterdir():
        (bad_xlsx_dir / p.name).write_bytes(p.read_bytes())
    headers = list(ACTIVE_FIELD_ORDER) + ["html_audit_score", "publish_status", "pipeline_status"]
    row = ["ok"] * 63
    row[5] = ""  # Clear active column 6
    (bad_xlsx_dir / "webpage_63col.xlsx").write_bytes(export_xlsx_bytes(headers, [row]))
    res_xlsx = rchain.validate_remote_pack(bad_xlsx_dir)
    assert res_xlsx["passed"] is False
    assert res_xlsx["xlsx_active_filled"] == 59
    assert ACTIVE_FIELD_ORDER[5] in res_xlsx["xlsx_empty_active_columns"]

    # 4) Wrong FAQ count in faq_10_deep.json
    bad_faq_dir = tmp_path / "bad_faq_pack"
    bad_faq_dir.mkdir()
    for p in valid_dir.iterdir():
        (bad_faq_dir / p.name).write_bytes(p.read_bytes())
    faqs = json.loads((bad_faq_dir / "faq_10_deep.json").read_text(encoding="utf-8"))
    (bad_faq_dir / "faq_10_deep.json").write_text(json.dumps(faqs[:9]), encoding="utf-8")
    res_faq = rchain.validate_remote_pack(bad_faq_dir)
    assert res_faq["passed"] is False
    assert res_faq["faq_count"] == 9

    # 5) Null value in schema_graph.json
    bad_schema_dir = tmp_path / "bad_schema_pack"
    bad_schema_dir.mkdir()
    for p in valid_dir.iterdir():
        (bad_schema_dir / p.name).write_bytes(p.read_bytes())
    schema = json.loads((bad_schema_dir / "schema_graph.json").read_text(encoding="utf-8"))
    schema["@graph"].append({"@type": "WebPage", "author": None})
    (bad_schema_dir / "schema_graph.json").write_text(json.dumps(schema), encoding="utf-8")
    res_schema = rchain.validate_remote_pack(bad_schema_dir)
    assert res_schema["passed"] is False
    assert res_schema["schema_null_values"] == 1
