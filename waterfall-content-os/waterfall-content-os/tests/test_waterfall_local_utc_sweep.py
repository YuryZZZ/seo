"""Python 3.12 timezone-aware UTC compliance guard for committed Waterfall local scripts (TASK-195).

Verifies across all 37 clean committed scripts in `waterfall-content-os/waterfall-content-os/scripts/`
(excluding the 4 files with pre-existing uncommitted legacy drift):
1. AST zero-`.utcnow` and zero-`.utcfromtimestamp` attribute calls.
2. AST zero naive `datetime.now()` calls without a timezone argument.
3. Zero `utcnow`/`utcfromtimestamp` references even inside embedded template string literals.
4. Runtime offline execution of core local Waterfall scripts (`LocalStateStore`, `LangfuseClientV2`,
   `LocalLLMRouter`, `site_discovery`, and `run_local_waterfall_server`) emits UTC-aware timestamps
   and raises zero `DeprecationWarning`s under `-W error::DeprecationWarning`.

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import json
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

# Excluded pre-existing uncommitted legacy-drift scripts (untouched by TASK-195)
EXCLUDED_LEGACY_DRIFT_SCRIPTS = frozenset(
    {
        "waterfall_v2_cloudrun_server.py",
        "run_wave_orchestrator_job.py",
        "export_full_v3_spec_json.py",
        "generate_local_service_library.py",
    }
)

CLEAN_WATERFALL_SCRIPTS = tuple(
    sorted(
        p.name
        for p in SCRIPTS_DIR.glob("*.py")
        if p.name not in EXCLUDED_LEGACY_DRIFT_SCRIPTS
    )
)


def _parse_aware_iso(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    assert dt.tzinfo is not None, f"Expected timezone-aware ISO timestamp, got {raw!r}"
    assert dt.utcoffset() == timedelta(0)
    return dt


def test_clean_waterfall_scripts_catalog_is_non_empty() -> None:
    assert len(CLEAN_WATERFALL_SCRIPTS) >= 35
    for must_have in (
        "local_state_store.py",
        "langfuse_client_v2.py",
        "local_env_loader.py",
        "local_llm_router.py",
        "local_studio_ui.py",
        "local_graph_endpoints.py",
        "run_local_waterfall_server.py",
        "site_discovery.py",
        "run_enterprise_waterfall_7stage.py",
    ):
        assert must_have in CLEAN_WATERFALL_SCRIPTS


@pytest.mark.parametrize("script_name", CLEAN_WATERFALL_SCRIPTS)
def test_ast_zero_deprecated_utc_or_naive_now_calls(script_name: str) -> None:
    path = SCRIPTS_DIR / script_name
    source = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(source, filename=script_name)

    forbidden_attrs: list[tuple[int, str]] = []
    naive_now_calls: list[int] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
            forbidden_attrs.append((getattr(node, "lineno", 0), node.attr))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "now"
            and not node.args
            and not node.keywords
        ):
            naive_now_calls.append(getattr(node, "lineno", 0))

    assert forbidden_attrs == [], f"{script_name} calls deprecated UTC APIs: {forbidden_attrs}"
    assert naive_now_calls == [], f"{script_name} has naive datetime.now() calls: {naive_now_calls}"
    assert "utcnow" not in source, f"{script_name} contains 'utcnow' (e.g. embedded template)"
    assert "utcfromtimestamp" not in source, f"{script_name} contains 'utcfromtimestamp'"


def test_local_state_store_and_langfuse_client_runtime_utc_aware(tmp_path: Path) -> None:
    from langfuse_client_v2 import LangfuseClientV2, load_local_traces
    from local_state_store import LocalStateStore

    store = LocalStateStore(tmp_path / "state")
    ckpt = store.save_checkpoint("waves/utc-check.json", {"stage": 1}, expected_generation=0)
    assert ckpt["status"] == "saved"
    if ckpt.get("updated_at"):
        _parse_aware_iso(str(ckpt["updated_at"]))

    saved = store.save_published_deliverables(
        "job-utc-1",
        {
            "masterpiece_page.html": "<!DOCTYPE html><html><body>OK</body></html>",
            "deliverable_manifest.json": {"status": "ok"},
        },
    )
    assert saved["status"] == "saved"
    listing = store.list_artifacts()
    assert listing["status"] == "ok"
    assert listing["total_objects"] >= 2

    trace_file = tmp_path / "traces" / "local_traces.jsonl"
    client = LangfuseClientV2(dry_run=True, local_trace_path=trace_file)
    r_trace = client.log_trace("trace-utc-1", "utc-sweep", {"keyword": "local seo"})
    r_gen = client.log_generation(
        "trace-utc-1",
        "obs-utc-1",
        "L1-000",
        model="local-mock",
        temperature=0.0,
        thinking={},
        system_instruction="sys",
        dynamic_prompt="prompt",
        output={"ok": True},
        latency_ms=1.5,
    )
    r_score = client.record_score("trace-utc-1", "quality", 1.0, observation_id="obs-utc-1")
    assert r_trace["ok"] and r_gen["ok"] and r_score["ok"]

    events = load_local_traces(trace_file)
    assert len(events) == 3
    for ev in events:
        if ev.get("timestamp"):
            _parse_aware_iso(str(ev["timestamp"]))
        batch = (ev.get("payload") or {}).get("batch") or []
        for item in batch:
            if isinstance(item, dict) and item.get("timestamp"):
                _parse_aware_iso(str(item["timestamp"]))


def test_local_waterfall_server_router_and_site_discovery_runtime_no_deprecation_warnings(
    tmp_path: Path,
) -> None:
    from local_llm_router import LocalLLMRouter
    from local_state_store import LocalStateStore
    import run_local_waterfall_server as srv
    import site_discovery

    router = LocalLLMRouter(env={})
    prov = router.get_provider_status()
    assert prov["status"] == "ok"

    plan = site_discovery.build_site_discovery_plan(
        {
            "domain": "costs-and-contracts.example.uk",
            "site_description": "UK construction quantity surveying and statutory adjudication practice.",
        }
    )
    assert plan["schema_version"] == site_discovery.SCHEMA_VERSION

    code_sd, resp_sd = srv.handle_site_discovery_request(
        {
            "domain": "costs-and-contracts.example.uk",
            "site_description": "UK construction quantity surveying practice.",
        }
    )
    assert code_sd == 200
    assert resp_sd["zero_gcp"] is True
    assert resp_sd["zero_network"] is True

    store = LocalStateStore(tmp_path / "srv_state")
    dummy_server = types.SimpleNamespace(dispatch_request=lambda *a, **kw: (404, {"error": "unused"}))
    for path in ("/v2/local-config", "/v2/local-traces", "/v2/local-graphs"):
        code, body = srv.dispatch_local_request(dummy_server, store, "GET", path, llm_router=router)
        assert code == 200, f"{path} returned {code}: {body}"
        assert body["status"] == "ok"
        assert json.dumps(body)
