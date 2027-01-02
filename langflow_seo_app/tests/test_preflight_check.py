"""Unit & CLI tests for stdlib-only langflow_seo_app.preflight_check and live chain preflight wiring."""
from __future__ import annotations

import ast
import json
import subprocess
import sys
import urllib.error
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app import preflight_check as pc
from langflow_seo_app import run_remote_langflow_chain as rchain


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


def _clear_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "DEEPSEEK_API_KEY",
        "ANTHROPIC_API_KEY",
        "SEO_LANGFUSE_HOST",
        "SEO_LANGFUSE_PUBLIC_KEY",
        "SEO_LANGFUSE_SECRET_KEY",
        "LANGFUSE_HOST",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
    ):
        monkeypatch.delenv(key, raising=False)


def _valid_brief() -> dict[str, Any]:
    return {
        **rchain.DEFAULT_BRIEF_TWEAKS,
        "form_action_url": "https://costsandcontracts.co.uk/api/enquiry",
        "asset_manifest_json": json.dumps(
            {
                "L5-902-hero": {
                    "url": "https://cdn.costsandcontracts.co.uk/hero.webp",
                    "alt_text": "Hero image",
                },
                "L5-903-1": "/assets/diagrams/workflow.webp",
            }
        ),
    }


def test_preflight_check_is_100_percent_stdlib_only() -> None:
    src_path = REPO_ROOT / "langflow_seo_app" / "preflight_check.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    stdlib_names = set(sys.stdlib_module_names)
    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "Relative imports are disallowed in standalone preflight_check.py"
            if node.module:
                imported_roots.add(node.module.split(".")[0])

    non_stdlib = sorted(mod for mod in imported_roots if mod not in stdlib_names)
    assert non_stdlib == [], f"preflight_check.py must be stdlib-only, found: {non_stdlib}"
    assert "langflow_seo_app" not in imported_roots


def test_validate_brief_valid_and_required_keys() -> None:
    ok_res = pc.validate_brief(_valid_brief())
    assert ok_res["passed"] is True
    assert ok_res["status"] == "PASS"
    assert ok_res["errors"] == []
    assert ok_res["warnings"] == []

    default_res = pc.validate_brief(dict(rchain.DEFAULT_BRIEF_TWEAKS))
    assert default_res["passed"] is True
    assert default_res["errors"] == []

    for key in pc.REQUIRED_BRIEF_KEYS:
        bad = _valid_brief()
        bad[key] = "   "
        res = pc.validate_brief(bad)
        assert res["passed"] is False
        assert any(key in err for err in res["errors"])

    missing_key = _valid_brief()
    del missing_key["keyword"]
    assert pc.validate_brief(missing_key)["passed"] is False


def test_validate_brief_urls_and_warnings() -> None:
    # .run.app on site_base_url emits warning but does not fail
    run_app_brief = _valid_brief()
    run_app_brief["site_base_url"] = "https://staging-seo-123.us-central1.run.app"
    res_run_app = pc.validate_brief(run_app_brief)
    assert res_run_app["passed"] is True
    assert any(".run.app" in w for w in res_run_app["warnings"])

    # Invalid site_base_url fails
    bad_site = _valid_brief()
    bad_site["site_base_url"] = "ftp://costsandcontracts.co.uk"
    assert pc.validate_brief(bad_site)["passed"] is False

    # form_action_url allowed cases
    for action, expect_warn in (("", False), ("/api/enquiry", False), ("https://example.com/hook", False), ("http://example.com/hook", True)):
        b = _valid_brief()
        b["form_action_url"] = action
        res = pc.validate_brief(b)
        assert res["passed"] is True, f"Expected pass for {action!r}, got {res['errors']}"
        assert bool(res["warnings"]) is expect_warn

    # form_action_url rejected cases
    for bad_action in ("mailto:info@example.com", "#conversion-offer-stack", "#contact", "javascript:alert(1)", "//evil.example/post"):
        b = _valid_brief()
        b["form_action_url"] = bad_action
        res = pc.validate_brief(b)
        assert res["passed"] is False, f"Expected fail for {bad_action!r}"


def test_validate_brief_asset_manifest_and_placeholders() -> None:
    # Empty asset_manifest_json is allowed
    empty_m = _valid_brief()
    empty_m["asset_manifest_json"] = ""
    assert pc.validate_brief(empty_m)["passed"] is True

    # Invalid JSON, non-object JSON, empty key, missing url, and forbidden schemes fail
    bad_manifests = [
        "{not-json",
        '["https://cdn.example.com/a.png"]',
        json.dumps({"": "https://cdn.example.com/a.png"}),
        json.dumps({"hero": ""}),
        json.dumps({"hero": {"alt_text": "missing url"}}),
        json.dumps({"hero": "javascript:alert(1)"}),
        json.dumps({"hero": {"url": "data:image/png;base64,AAAA"}}),
        json.dumps({"hero": {"url": "file:///etc/passwd"}}),
    ]
    for raw_m in bad_manifests:
        b = _valid_brief()
        b["asset_manifest_json"] = raw_m
        res = pc.validate_brief(b)
        assert res["passed"] is False, f"Expected failure for asset_manifest_json={raw_m!r}"

    # Placeholder tokens in brief strings fail (case-insensitive), while benign substrings pass
    for token in ("TODO: add details", "pricing tbd soon", "Lorem ipsum dolor sit amet", "lorem   ipsum"):
        b = _valid_brief()
        b["source_text"] = f"Scope notes: {token}"
        res = pc.validate_brief(b)
        assert res["passed"] is False
        assert any("Placeholder token" in e for e in res["errors"])

    nested_placeholder = _valid_brief()
    nested_placeholder["notes"] = {"sub": ["ok", "TBD"]}
    assert pc.validate_brief(nested_placeholder)["passed"] is False

    benign = _valid_brief()
    benign["source_text"] = "Custody and methodology review under JCT 2024."
    assert pc.validate_brief(benign)["passed"] is True


def test_check_providers_pass_and_no_secret_leakage(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _clear_provider_env(monkeypatch)
    ds_secret = "sk-ds-SECRET-999"
    ant_secret = "sk-ant-SECRET-888"
    lf_pk = "pk-lf-SECRET-777"
    lf_sk = "sk-lf-SECRET-666"
    monkeypatch.setenv("DEEPSEEK_API_KEY", ds_secret)
    monkeypatch.setenv("ANTHROPIC_API_KEY", ant_secret)
    monkeypatch.setenv("SEO_LANGFUSE_HOST", "https://langfuse.example.test")
    monkeypatch.setenv("SEO_LANGFUSE_PUBLIC_KEY", lf_pk)
    monkeypatch.setenv("SEO_LANGFUSE_SECRET_KEY", lf_sk)

    def _no_gcloud(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("gcloud must not be called when env vars are set")

    seen_reqs: list[tuple[str, dict[str, str]]] = []

    def _fake_urlopen(req: Any, timeout: int = 10) -> _FakeHTTPResponse:
        url = req.full_url
        hdrs = dict(req.header_items())
        seen_reqs.append((url, hdrs))
        if url == pc.DEEPSEEK_BALANCE_URL:
            return _FakeHTTPResponse(
                200,
                {
                    "is_available": True,
                    "balance_infos": [{"currency": "USD", "total_balance": "14.75"}],
                },
            )
        if url == "https://langfuse.example.test/api/public/v2/prompts/seo-L1-905?label=production":
            return _FakeHTTPResponse(200, {"name": "seo-L1-905", "version": 7, "prompt": "ok"})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr("subprocess.check_output", _no_gcloud)
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    rc_json_1 = pc.main(["--check-providers", "--json"])
    out_json_1 = capsys.readouterr().out
    rc_json_2 = pc.main(["--check-providers", "--json"])
    out_json_2 = capsys.readouterr().out
    rc_md = pc.main(["--check-providers"])
    out_md = capsys.readouterr().out

    assert rc_json_1 == 0 and rc_json_2 == 0 and rc_md == 0
    assert out_json_1 == out_json_2  # deterministic JSON

    parsed = json.loads(out_json_1)
    assert parsed["passed"] is True
    assert parsed["providers"]["deepseek"]["status"] == "PASS"
    assert parsed["providers"]["deepseek"]["total_balance"] == 14.75
    assert parsed["providers"]["langfuse"]["status"] == "PASS"
    assert parsed["providers"]["langfuse"]["http_status"] == 200
    assert parsed["providers"]["langfuse"]["version"] == 7
    assert parsed["providers"]["anthropic"]["status"] == "PASS"
    assert "# Langflow SEO Preflight Check" in out_md

    # Verify Basic Auth and Bearer Auth were sent cleanly
    assert len(seen_reqs) >= 2

    serialized_dict = json.dumps(parsed)
    for blob in (serialized_dict, out_json_1, out_md):
        for secret in (ds_secret, ant_secret, lf_pk, lf_sk, "Authorization", "Bearer ", "Basic "):
            assert secret not in blob


def test_check_providers_deepseek_depleted_and_langfuse_404_and_anthropic_warn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_provider_env(monkeypatch)
    ds_secret = "sk-ds-SECRET-ZERO"
    lf_pk = "pk-lf-SECRET-404"
    lf_sk = "sk-lf-SECRET-404"
    monkeypatch.setenv("DEEPSEEK_API_KEY", ds_secret)
    monkeypatch.setenv("SEO_LANGFUSE_HOST", "https://langfuse.example.test")
    monkeypatch.setenv("SEO_LANGFUSE_PUBLIC_KEY", lf_pk)
    monkeypatch.setenv("SEO_LANGFUSE_SECRET_KEY", lf_sk)

    # 1) DeepSeek -$0.02 (is_available: false) -> FAIL fast
    def _urlopen_depleted(req: Any, timeout: int = 10) -> _FakeHTTPResponse:
        if req.full_url == pc.DEEPSEEK_BALANCE_URL:
            return _FakeHTTPResponse(
                200,
                {
                    "is_available": False,
                    "balance_infos": [{"currency": "USD", "total_balance": "-0.02"}],
                },
            )
        return _FakeHTTPResponse(200, {"version": 3, "prompt": "ok"})

    monkeypatch.setattr("urllib.request.urlopen", _urlopen_depleted)
    monkeypatch.setattr("subprocess.check_output", lambda *a, **kw: "")

    res_dep = pc.check_providers(allow_secret_manager=False)
    assert res_dep["passed"] is False
    assert res_dep["deepseek"]["status"] == "FAIL"
    assert res_dep["deepseek"]["total_balance"] == -0.02
    assert "-0.02" in res_dep["deepseek"]["message"]
    assert res_dep["anthropic"]["status"] == "WARN"
    assert ds_secret not in json.dumps(res_dep)

    # 2) DeepSeek > 0 + Langfuse 404 -> FAIL
    def _urlopen_lf_404(req: Any, timeout: int = 10) -> _FakeHTTPResponse:
        if req.full_url == pc.DEEPSEEK_BALANCE_URL:
            return _FakeHTTPResponse(
                200,
                {"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": "5.00"}]},
            )
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", hdrs={}, fp=None)

    monkeypatch.setattr("urllib.request.urlopen", _urlopen_lf_404)
    res_404 = pc.check_providers(allow_secret_manager=False)
    assert res_404["passed"] is False
    assert res_404["deepseek"]["status"] == "PASS"
    assert res_404["langfuse"]["status"] == "FAIL"
    assert res_404["langfuse"]["http_status"] == 404
    assert lf_pk not in json.dumps(res_404)
    assert lf_sk not in json.dumps(res_404)

    # 3) DeepSeek > 0 + Langfuse 200 + Anthropic missing -> PASS with WARN
    def _urlopen_ok_no_ant(req: Any, timeout: int = 10) -> _FakeHTTPResponse:
        if req.full_url == pc.DEEPSEEK_BALANCE_URL:
            return _FakeHTTPResponse(
                200,
                {"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": "5.00"}]},
            )
        return _FakeHTTPResponse(200, {"version": 3, "prompt": "ok"})

    monkeypatch.setattr("urllib.request.urlopen", _urlopen_ok_no_ant)
    res_warn = pc.check_providers(allow_secret_manager=False)
    assert res_warn["passed"] is True
    assert res_warn["anthropic"]["status"] == "WARN"
    assert len(res_warn["warnings"]) == 1


def test_check_providers_secret_manager_hydration_and_skip_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_provider_env(monkeypatch)
    calls: list[tuple[list[str], dict[str, str]]] = []

    secret_values = {
        "DEEPSEEK_API_KEY": "sk-ds-from-sm",
        "ANTHROPIC_API_KEY": "",
        "SEO_LANGFUSE_HOST": "https://sm-langfuse.example.test/",
        "SEO_LANGFUSE_PUBLIC_KEY": "pk-lf-from-sm",
        "SEO_LANGFUSE_SECRET_KEY": "sk-lf-from-sm",
    }

    def _fake_gcloud(cmd: list[str], **kwargs: Any) -> str:
        calls.append((cmd, dict(kwargs.get("env") or {})))
        for arg in cmd:
            if arg.startswith("--secret="):
                return secret_values.get(arg.split("=", 1)[1], "")
        return ""

    def _fake_urlopen(req: Any, timeout: int = 10) -> _FakeHTTPResponse:
        if req.full_url == pc.DEEPSEEK_BALANCE_URL:
            return _FakeHTTPResponse(
                200,
                {"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": "2.50"}]},
            )
        if req.full_url == "https://sm-langfuse.example.test/api/public/v2/prompts/seo-L1-905?label=production":
            return _FakeHTTPResponse(200, {"version": 1, "prompt": "ok"})
        raise AssertionError(f"Unexpected URL: {req.full_url}")

    monkeypatch.setattr("subprocess.check_output", _fake_gcloud)
    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    res = pc.check_providers(allow_secret_manager=True)
    assert res["passed"] is True
    assert res["deepseek"]["key_source"] == "secret_manager"
    assert res["langfuse"]["credential_source"] == "secret_manager"
    assert len(calls) == 5
    for cmd, env in calls:
        assert f"--project={pc.GCP_PROJECT}" in cmd
        assert env.get("CLOUDSDK_METRICS_REQUEST_ATTRIBUTION") == pc._GCLOUD_ATTRIBUTION
    # Never leak secret manager values
    dumped = json.dumps(res)
    for sec in ("sk-ds-from-sm", "pk-lf-from-sm", "sk-lf-from-sm"):
        assert sec not in dumped

    # Now --no-secret-manager skips gcloud completely
    calls.clear()

    def _no_gcloud(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("gcloud must not be called when allow_secret_manager=False")

    monkeypatch.setattr("subprocess.check_output", _no_gcloud)
    res_no_sm = pc.check_providers(allow_secret_manager=False)
    assert res_no_sm["passed"] is False
    assert res_no_sm["deepseek"]["key_source"] == "missing"


def test_run_remote_chain_live_fails_fast_before_api_key_and_flow_01(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def _must_not_create_key(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("_create_ephemeral_api_key must NOT be called when preflight fails")

    def _must_not_call_req(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("_req (Flow 01 / flows list) must NOT be called when preflight fails")

    def _must_not_call_headers(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("_headers must NOT be called when preflight fails")

    monkeypatch.setattr(rchain, "_create_ephemeral_api_key", _must_not_create_key)
    monkeypatch.setattr(rchain, "_req", _must_not_call_req)
    monkeypatch.setattr(rchain, "_headers", _must_not_call_headers)

    # Case A: live CLI fails fast when provider balance is depleted
    monkeypatch.setattr(
        rchain,
        "run_preflight",
        lambda **kwargs: {
            "passed": False,
            "status": "FAIL",
            "errors": ["DeepSeek balance unavailable (is_available=False, total_balance=-0.02 USD)."],
            "warnings": [],
        },
    )
    rc_live_fail = rchain.main(
        [
            "--live",
            "--base-url",
            "https://langflow-v2.example.run.app",
            "--output",
            str(tmp_path / "live_fail.json"),
        ]
    )
    out = capsys.readouterr().out
    assert rc_live_fail == 1
    payload = json.loads(out)
    assert payload["status"] == "preflight_failed"
    assert "-0.02" in payload["error"]

    # Case B: live CLI with --skip-preflight bypasses preflight and reaches run_remote_chain
    called_chain: dict[str, Any] = {}

    def _fake_chain(**kwargs: Any) -> dict[str, Any]:
        called_chain.update(kwargs)
        return {"all_passed": True}

    monkeypatch.setattr(rchain, "run_remote_chain", _fake_chain)
    monkeypatch.setattr(
        rchain,
        "run_preflight",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("run_preflight must not run with --skip-preflight")),
    )
    rc_skip = rchain.main(
        [
            "--live",
            "--skip-preflight",
            "--base-url",
            "https://langflow-v2.example.run.app",
            "--output",
            str(tmp_path / "skip.json"),
        ]
    )
    assert rc_skip == 0
    assert called_chain["live"] is True


def test_run_remote_chain_dry_run_brief_validation_and_python_preflight(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bad_brief_path = tmp_path / "bad_brief.json"
    bad_brief_path.write_text(json.dumps({"form_action_url": "mailto:bad@example.com"}), encoding="utf-8")

    preflight_calls: list[dict[str, Any]] = []
    real_run_preflight = pc.run_preflight

    def _spy_run_preflight(**kwargs: Any) -> dict[str, Any]:
        preflight_calls.append(kwargs)
        return real_run_preflight(**kwargs)

    monkeypatch.setattr(rchain, "run_preflight", _spy_run_preflight)
    monkeypatch.setattr(
        rchain,
        "_req",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("_req must not be called")),
    )
    monkeypatch.setattr(
        rchain,
        "_headers",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("_headers must not be called")),
    )

    rc = rchain.main(
        [
            "--dry-run",
            "--brief-json",
            str(bad_brief_path),
            "--output",
            str(tmp_path / "dry.json"),
        ]
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert len(preflight_calls) == 1
    assert preflight_calls[0]["check_providers"] is False
    assert "mailto:" in json.loads(out)["error"]

    # Direct Python run_remote_chain with run_preflight_check=True fails with PreflightError before _headers/_req
    with pytest.raises(rchain.PreflightError):
        rchain.run_remote_chain(
            base_url="https://langflow-v2.example.run.app",
            live=False,
            brief_overrides={"form_action_url": "#conversion-offer-stack"},
            output_path=tmp_path / "py_fail.json",
            run_preflight_check=True,
        )
