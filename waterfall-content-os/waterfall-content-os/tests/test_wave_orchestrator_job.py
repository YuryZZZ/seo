#!/usr/bin/env python3
"""Unit tests for run_wave_orchestrator_job.py (W7 audience derivation & --no-defer-media)."""
from __future__ import annotations

import importlib.util
import json
import sys
import urllib.parse
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "run_wave_orchestrator_job.py"


def _load_mod():
    spec = importlib.util.spec_from_file_location("run_wave_orchestrator_job", str(SCRIPT_PATH))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["run_wave_orchestrator_job"] = mod
    spec.loader.exec_module(mod)
    return mod


class _FakeResponse:
    def __init__(self, body: str | dict) -> None:
        self._raw = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_normalize_audience_strips_trailing_slash_and_path() -> None:
    mod = _load_mod()
    assert mod._normalize_audience("https://example.run.app/") == "https://example.run.app"
    assert mod._normalize_audience("https://example.run.app/v2/extra/") == "https://example.run.app"
    assert mod._normalize_audience("  https://example.run.app  ") == "https://example.run.app"


def test_identity_token_derives_audience_from_base_url_ignoring_env(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _load_mod()
    mod._TOKEN_CACHE.clear()
    monkeypatch.delenv("WATERFALL_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("K_SERVICE", "test-service")

    seen_urls: list[str] = []

    def fake_urlopen(req, timeout=5):  # noqa: ANN001, ARG001
        seen_urls.append(req.full_url)
        return _FakeResponse("id-tok-123")

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake_urlopen)

    # Case 1: SEO_WATERFALL_V2_URL unset
    monkeypatch.delenv("SEO_WATERFALL_V2_URL", raising=False)
    tok = mod._identity_token(base_url="https://example.run.app/")
    assert tok == "id-tok-123"
    assert len(seen_urls) == 1
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(seen_urls[0]).query)
    assert q["audience"] == ["https://example.run.app"]

    # Case 2: SEO_WATERFALL_V2_URL set to a different URL — must NOT override base_url
    mod._TOKEN_CACHE.clear()
    monkeypatch.setenv("SEO_WATERFALL_V2_URL", "https://divergent-env.run.app/")
    tok2 = mod._identity_token(base_url="https://example.run.app/")
    assert tok2 == "id-tok-123"
    assert len(seen_urls) == 2
    q2 = urllib.parse.parse_qs(urllib.parse.urlsplit(seen_urls[1]).query)
    assert q2["audience"] == ["https://example.run.app"]


def test_cli_defer_media_flags_in_main(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _load_mod()
    captured: list[bool] = []

    def fake_run_wave_job(base_url, intake, **kwargs):  # noqa: ANN001, ARG001
        captured.append(kwargs["defer_media"])
        return {"stage_status": "PASS"}

    monkeypatch.setattr(mod, "run_wave_job", fake_run_wave_job)

    base_argv = ["--base-url", "https://example.run.app/", "--gcs-bucket", "bkt", "--job-id", "j1", "--keyword", "kw"]
    assert mod.main(base_argv) == 0
    assert mod.main(base_argv + ["--defer-media"]) == 0
    assert mod.main(base_argv + ["--no-defer-media"]) == 0
    assert captured == [True, True, False]


def test_main_end_to_end_base_url_audience_and_no_defer_media(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _load_mod()
    mod._TOKEN_CACHE.clear()
    monkeypatch.delenv("WATERFALL_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("CLOUD_RUN_JOB", "wave-job")
    monkeypatch.setenv("SEO_WATERFALL_V2_URL", "https://wrong-env.run.app/")

    recorded_meta_audiences: list[str] = []
    recorded_http: list[tuple[str, str, dict | None]] = []

    def fake_urlopen(req, timeout=5):  # noqa: ANN001, ARG001
        url = req.full_url
        if "metadata.google.internal" in url:
            aud = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["audience"][0]
            recorded_meta_audiences.append(aud)
            return _FakeResponse("meta-token-abc")
        payload = json.loads(req.data.decode("utf-8")) if req.data else None
        recorded_http.append((req.get_method(), url, payload))
        if "/v2/jobs/wave-plan" in url:
            return _FakeResponse({"waves": [{"wave_id": "w1", "stage_level": 1, "field_ids": ["L1-000"]}]})
        if "/v2/jobs/run-wave" in url:
            return _FakeResponse(
                {"stage_status": "PASS", "completed_columns": ["L1-000"], "row_context": {"L1-000": "ok"}}
            )
        if "/v2/assemble-deliverable" in url:
            return _FakeResponse({"summary": {"ok": True}, "gcs_upload": {"uploaded": True}})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake_urlopen)

    rc = mod.main(
        [
            "--base-url",
            "https://example.run.app/",
            "--gcs-bucket",
            "test-assets-bucket",
            "--job-id",
            "job-42",
            "--keyword",
            "commercial roofing",
            "--no-defer-media",
        ]
    )
    assert rc == 0
    assert recorded_meta_audiences == ["https://example.run.app"]
    assert recorded_http[0][0] == "GET"
    assert recorded_http[0][1].startswith("https://example.run.app/v2/jobs/wave-plan?")
    assert "defer_media=false" in recorded_http[0][1]
    assert recorded_http[1][2] is not None
    assert recorded_http[1][2]["defer_media"] is False
    assert recorded_http[2][2] is not None
    assert recorded_http[2][2]["defer_media"] is False
