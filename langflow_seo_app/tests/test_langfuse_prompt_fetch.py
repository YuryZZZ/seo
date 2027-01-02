"""Unit tests for live Langfuse production prompt fetch, TTL cache, and run_flows wiring."""
from __future__ import annotations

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

import langflow_seo_app.run_flows as run_flows
import langflow_seo_app.shared.routing_policy as rp


class _FakeHTTPResp:
    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status = status
        self._raw = json.dumps(body).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResp":
        return self

    def __exit__(self, *args: Any) -> None:
        return None


def _make_policy_file(tmp_path: Path) -> Path:
    policy_path = tmp_path / "optimal_routing_policy.json"
    rp.save_routing_policy(
        {
            "columns": {
                "L4-301": {
                    "model_id": "deepseek-reasoner",
                    "fallback_model": "deepseek-chat",
                    "prompt_variant": "field_tailored_v3",
                    "system_overlay": "Preserved system overlay.",
                    "prompt_overlay": "Local JSON fallback overlay for L4-301.",
                    "score": 0.91,
                    "judge_model": "claude-sonnet-5-6",
                }
            }
        },
        path=policy_path,
    )
    return policy_path


def _set_langfuse_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEO_LANGFUSE_HOST", "https://langfuse.example.test")
    monkeypatch.setenv("SEO_LANGFUSE_PUBLIC_KEY", "pk-lf-test-123")
    monkeypatch.setenv("SEO_LANGFUSE_SECRET_KEY", "sk-lf-secret-xyz")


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


def test_fetch_production_prompt_ttl_cache_expiry_and_clear(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rp.clear_prompt_cache()
    policy_path = _make_policy_file(tmp_path)
    _set_langfuse_env(monkeypatch)

    clock = {"now": 100.0}
    monkeypatch.setattr(rp.time, "monotonic", lambda: clock["now"])

    calls: list[str] = []

    def _fake_urlopen(req: Any, timeout: int = 15) -> _FakeHTTPResp:
        calls.append(req.full_url)
        return _FakeHTTPResp(
            200,
            {
                "name": "seo-L4-301",
                "prompt": f"Live prompt v{len(calls)}",
                "version": len(calls),
                "labels": ["production"],
            },
        )

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    first = rp.fetch_production_prompt("seo-L4-301", policy_path=policy_path, ttl_s=60)
    assert first["source"] == "langfuse"
    assert first["prompt"] == "Live prompt v1"
    assert first["version"] == 1
    assert len(calls) == 1

    # Second fetch within TTL makes 0 HTTP calls
    clock["now"] = 130.0
    second = rp.fetch_production_prompt("seo-L4-301", policy_path=policy_path, ttl_s=60)
    assert second["source"] == "langfuse"
    assert second["prompt"] == "Live prompt v1"
    assert len(calls) == 1

    # use_cache=False bypasses cache
    uncached = rp.fetch_production_prompt("seo-L4-301", policy_path=policy_path, use_cache=False)
    assert uncached["prompt"] == "Live prompt v2"
    assert len(calls) == 2

    # Advance past expiry (100 + 60 = 160) -> fetches fresh
    clock["now"] = 161.0
    expired = rp.fetch_production_prompt("seo-L4-301", policy_path=policy_path, ttl_s=60)
    assert expired["prompt"] == "Live prompt v3"
    assert len(calls) == 3

    # clear_prompt_cache() forces fresh fetch immediately
    rp.clear_prompt_cache()
    assert len(rp._PROMPT_CACHE) == 0
    after_clear = rp.fetch_production_prompt("seo-L4-301", policy_path=policy_path, ttl_s=60)
    assert after_clear["prompt"] == "Live prompt v4"
    assert len(calls) == 4
    rp.clear_prompt_cache()


def test_resolve_live_column_policy_langfuse_override_and_preserves_models(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rp.clear_prompt_cache()
    policy_path = _make_policy_file(tmp_path)
    _set_langfuse_env(monkeypatch)

    seen_urls: list[str] = []

    def _fake_urlopen(req: Any, timeout: int = 15) -> _FakeHTTPResp:
        seen_urls.append(req.full_url)
        return _FakeHTTPResp(
            200,
            {
                "name": "seo-L4-301",
                "prompt": "Remote Langfuse production overlay for L4-301.",
                "version": 7,
                "labels": ["production"],
            },
        )

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    pol = rp.resolve_live_column_policy("L4-301", policy_path=policy_path)
    assert seen_urls == ["https://langfuse.example.test/api/public/v2/prompts/seo-L4-301?label=production"]
    assert pol["prompt_source"] == "langfuse"
    assert pol["langfuse_prompt_version"] == 7
    assert pol["prompt_overlay"] == "Remote Langfuse production overlay for L4-301."
    assert pol["model_id"] == "deepseek-reasoner"
    assert pol["fallback_model"] == "deepseek-chat"
    assert pol["system_overlay"] == "Preserved system overlay."
    assert pol["judge_model"] == "claude-sonnet-5-6"

    # Second call uses TTL cache (still 1 HTTP call total)
    pol2 = rp.resolve_live_column_policy("L4-301", policy_path=policy_path)
    assert pol2["prompt_source"] == "langfuse"
    assert len(seen_urls) == 1
    rp.clear_prompt_cache()


def test_resolve_live_column_policy_safe_fallbacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    rp.clear_prompt_cache()
    policy_path = _make_policy_file(tmp_path)

    # 1) Missing creds -> local_json without hitting network
    _clear_langfuse_env(monkeypatch)

    def _boom_urlopen(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("network must not be called when creds are missing")

    monkeypatch.setattr("urllib.request.urlopen", _boom_urlopen)
    pol_missing = rp.resolve_live_column_policy("L4-301", policy_path=policy_path)
    assert pol_missing["prompt_source"] == "local_json"
    assert pol_missing["fallback_reason"] == "langfuse_creds_missing"
    assert pol_missing["prompt_overlay"] == "Local JSON fallback overlay for L4-301."

    # 2) HTTP 404 -> local_json fallback, not cached
    _set_langfuse_env(monkeypatch)

    def _404_urlopen(req: Any, timeout: int = 15) -> Any:
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b"missing"))

    monkeypatch.setattr("urllib.request.urlopen", _404_urlopen)
    pol_404 = rp.resolve_live_column_policy("L4-301", policy_path=policy_path)
    assert pol_404["prompt_source"] == "local_json"
    assert pol_404["fallback_reason"] == "http_404"
    assert pol_404["prompt_overlay"] == "Local JSON fallback overlay for L4-301."

    # 3) URLError / timeout -> local_json fallback, zero exceptions
    def _url_err_urlopen(req: Any, timeout: int = 15) -> Any:
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr("urllib.request.urlopen", _url_err_urlopen)
    pol_err = rp.resolve_live_column_policy("L4-301", policy_path=policy_path)
    assert pol_err["prompt_source"] == "local_json"
    assert "URLError" in pol_err["fallback_reason"]
    assert pol_err["prompt_overlay"] == "Local JSON fallback overlay for L4-301."

    # 4) Transient failure was NOT cached, so recovery to 200 succeeds immediately
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=15: _FakeHTTPResp(200, {"name": "seo-L4-301", "prompt": "Recovered", "version": 9}),
    )
    pol_ok = rp.resolve_live_column_policy("L4-301", policy_path=policy_path)
    assert pol_ok["prompt_source"] == "langfuse"
    assert pol_ok["prompt_overlay"] == "Recovered"
    assert pol_ok["langfuse_prompt_version"] == 9

    captured = capsys.readouterr()
    assert "sk-lf-secret-xyz" not in captured.out + captured.err
    assert "pk-lf-test-123" not in captured.out + captured.err
    rp.clear_prompt_cache()


def test_run_flows_no_langfuse_prompts_and_summary_prompt_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rp.clear_prompt_cache()
    _set_langfuse_env(monkeypatch)

    def _forbid_network(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Langfuse HTTP must not be called when use_langfuse_prompts=False")

    monkeypatch.setattr("urllib.request.urlopen", _forbid_network)

    # 1) Dry-run with use_langfuse_prompts=False completes cleanly without network
    dry_out = tmp_path / "dry"
    dry_summary = run_flows.run_all_flows(
        {
            "webpage_kind": "Main Service & Pricing Page",
            "keyword": "uk construction adjudication and contract advisory",
            "location": "United Kingdom",
            "site_base_url": "https://costsandcontracts.co.uk",
            "brand_name": "Costs & Contracts",
            "source_text": "JCT 2016/2024 and HGCRA 1996 only.",
        },
        dry_out,
        live=False,
        use_langfuse_prompts=False,
    )
    assert "prompt_sources" in dry_summary
    assert dry_summary["prompt_sources"] == {}
    disk_summary = json.loads((dry_out / "run_summary.json").read_text(encoding="utf-8"))
    assert disk_summary["prompt_sources"] == {}

    # 2) _exec_column_live_with_hygiene with use_langfuse_prompts=False records local_json & skips network
    seen_prompts: list[str] = []

    def _fake_llm(
        *,
        system: str,
        prompt: str,
        model_id: str,
        fallback_model: str,
        expect_json: bool,
        trace_name: str = "",
    ) -> tuple[Any, str]:
        seen_prompts.append(prompt)
        return "UK Construction Adjudication | Costs & Contracts", model_id

    monkeypatch.setattr(run_flows, "call_approved_llm", _fake_llm)
    node_tpl = {
        "field_id": {"value": "L4-301"},
        "output_type": {"value": "text"},
        "system_instruction": {"value": "Write SEO title."},
        "dynamic_prompt": {"value": "Base prompt."},
        "is_deterministic": {"value": False},
    }
    state_off = run_flows._exec_column_live_with_hygiene(
        node_tpl,
        {"brief": {"main_keyword": "uk construction adjudication"}, "fields": {}, "use_langfuse_prompts": False},
    )
    assert state_off["prompt_sources"]["L4-301"] == "local_json"

    # 3) _exec_column_live_with_hygiene with Langfuse 200 records langfuse & deduplicates overlay
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=15: _FakeHTTPResp(
            200,
            {"name": "seo-L4-301", "prompt": "UNIQUE_LANGFUSE_OVERLAY_V5", "version": 5},
        ),
    )
    node_tpl_dup = {
        "field_id": {"value": "L4-301"},
        "output_type": {"value": "text"},
        "system_instruction": {"value": "Write SEO title."},
        "dynamic_prompt": {"value": "Base prompt already containing UNIQUE_LANGFUSE_OVERLAY_V5."},
        "is_deterministic": {"value": False},
    }
    state_on = run_flows._exec_column_live_with_hygiene(
        node_tpl_dup,
        {"brief": {"main_keyword": "uk construction adjudication"}, "fields": {}, "use_langfuse_prompts": True},
    )
    assert state_on["prompt_sources"]["L4-301"] == "langfuse"
    assert seen_prompts[-1].count("UNIQUE_LANGFUSE_OVERLAY_V5") == 1

    # 4) CLI --no-langfuse-prompts wires use_langfuse_prompts=False into run_all_flows
    recorded_kwargs: dict[str, Any] = {}

    def _fake_run_all(intake: dict[str, Any], out_dir: Path, **kw: Any) -> dict[str, Any]:
        recorded_kwargs.update(kw)
        return {"prompt_sources": {}}

    monkeypatch.setattr(run_flows, "run_all_flows", _fake_run_all)
    monkeypatch.setattr(sys, "argv", ["run_flows.py", "--no-langfuse-prompts", "--output-dir", str(tmp_path / "cli")])
    assert run_flows.main() == 0
    assert recorded_kwargs["use_langfuse_prompts"] is False
    rp.clear_prompt_cache()
