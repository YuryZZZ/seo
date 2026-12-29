"""Tests for W2 research-brief handshake, contract runtime enforcement, W5 direct budget cap, and W6 direct Anthropic settings."""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

WATERFALL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = WATERFALL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_enterprise_waterfall_7stage as wf  # noqa: E402


class _FakeHTTPResp(io.BytesIO):
    def __enter__(self) -> "_FakeHTTPResp":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


def _canonical_sha(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest().lower()


# ---------------------------------------------------------------------------
# W2: Research brief loading (GCS client, fetcher, local allowlist, traversal)
# ---------------------------------------------------------------------------
def test_load_research_brief_gs_uri_fake_gcs_client_and_fetcher() -> None:
    brief = {
        "schema_version": "4.8",
        "keyword": "commercial solar roofing",
        "location": "United Kingdom",
        "serp": {"organic_results": [{"rank": 1, "url": "https://example.org/solar", "title": "Solar Roofs"}]},
        "own": {"search_console": {"clicks": 420, "impressions": 9100}},
        "competitors": [{"domain": "competitor.example", "word_count": 2100}],
        "gaps": ["Missing 25-year ROI breakdown"],
    }
    raw_bytes = json.dumps(brief, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    sha = hashlib.sha256(raw_bytes).hexdigest()

    class _FakeBlob:
        def __init__(self, payload: bytes) -> None:
            self._payload = payload

        def download_as_bytes(self, timeout: float | None = None) -> bytes:
            return self._payload

    class _FakeBucket:
        def __init__(self, mapping: dict[str, bytes]) -> None:
            self._mapping = mapping

        def blob(self, blob_name: str) -> _FakeBlob:
            if blob_name not in self._mapping:
                raise FileNotFoundError(blob_name)
            return _FakeBlob(self._mapping[blob_name])

    class _FakeGCSClient:
        def __init__(self, mapping: dict[str, dict[str, bytes]]) -> None:
            self._mapping = mapping

        def bucket(self, name: str) -> _FakeBucket:
            return _FakeBucket(self._mapping[name])

    fake_client = _FakeGCSClient({"seo-briefs": {"runs/brief-01.json": raw_bytes}})
    loaded_via_client = wf.load_research_brief(
        {"research_brief_path": "gs://seo-briefs/runs/brief-01.json", "research_brief_sha256": sha},
        gcs_client=fake_client,
    )
    assert loaded_via_client == brief

    seen_uris: list[str] = []

    def _fetcher(gs_uri: str) -> bytes:
        seen_uris.append(gs_uri)
        return raw_bytes

    loaded_via_fetcher = wf.load_research_brief(
        {"research_brief_path": "gs://seo-briefs/runs/brief-01.json", "research_brief_sha256": sha},
        gcs_fetcher=_fetcher,
    )
    assert loaded_via_fetcher == brief
    assert seen_uris == ["gs://seo-briefs/runs/brief-01.json"]


def test_load_research_brief_rejects_traversal_bad_schemes_and_sha_mismatch(tmp_path: Path) -> None:
    brief = {"keyword": "heat pump servicing", "serp": {"organic": []}}
    brief_file = tmp_path / "valid_brief.json"
    brief_bytes = json.dumps(brief).encode("utf-8")
    brief_file.write_bytes(brief_bytes)

    loaded = wf.load_research_brief(
        {
            "research_brief_path": str(brief_file),
            "research_brief_sha256": hashlib.sha256(brief_bytes).hexdigest(),
        },
        allowed_base_dirs=[tmp_path],
    )
    assert loaded == brief

    for bad_path in (
        "../../etc/passwd",
        str(tmp_path / ".." / "escape.json"),
        "~/secret_brief.json",
        "file:///etc/passwd",
        "http://169.254.169.254/latest/meta-data",
    ):
        with pytest.raises(ValueError):
            wf.load_research_brief({"research_brief_path": bad_path}, allowed_base_dirs=[tmp_path])

    outside_file = tmp_path / "sub" / "outside.json"
    outside_file.parent.mkdir(parents=True, exist_ok=True)
    outside_file.write_text('{"keyword":"x"}', encoding="utf-8")
    allowed_only = tmp_path / "allowed_only"
    allowed_only.mkdir()
    with pytest.raises(ValueError, match="outside allowed directory"):
        wf.load_research_brief({"research_brief_path": str(outside_file)}, allowed_base_dirs=[allowed_only])

    with pytest.raises(ValueError, match="research_brief_sha256 mismatch"):
        wf.load_research_brief(
            {"research_brief_path": str(brief_file), "research_brief_sha256": "0" * 64},
            allowed_base_dirs=[tmp_path],
        )

    bad_gs = wf.load_research_brief({"research_brief_path": "gs://bucket-only"})
    assert isinstance(bad_gs, dict) and "missing_data" in bad_gs


# ---------------------------------------------------------------------------
# W2: Prompt injection & real run loop gating (research_brief + evidence)
# ---------------------------------------------------------------------------
def test_render_dynamic_prompt_includes_loaded_research_brief_for_l2_102_and_never_asks_to_infer(
    tmp_path: Path,
) -> None:
    brief = {
        "schema_version": "4.8",
        "keyword": "industrial heat recovery",
        "serp": {
            "top_urls": ["https://competitor-one.example/heat-recovery"],
            "monthly_search_volume": 2400,
        },
        "competitors": [{"domain": "competitor-one.example", "h2_count": 9}],
        "own": {"search_console": {"impressions": 5000, "clicks": 310}},
    }
    brief_path = tmp_path / "brief_l2.json"
    brief_path.write_text(json.dumps(brief), encoding="utf-8")

    state = wf.init_pipeline_state(
        content_type="main_service_page",
        keyword="industrial heat recovery",
        location="United Kingdom",
        analysis_date="2026-12-28",
        initial_inputs={"research_brief_path": str(brief_path)},
        allowed_base_dirs=[tmp_path],
    )
    assert state.get("research_brief") == brief

    bundle = wf.load_enterprise_bundle()
    l2_102_def = bundle["fields_by_id"]["L2-102"]
    ctx_id, ctx_name = wf._state_context_maps(state)
    prompt = wf.render_dynamic_prompt(l2_102_def, ctx_name, ctx_id)
    assert "competitor-one.example" in prompt
    assert "2400" in prompt
    assert "RESEARCH BRIEF" in prompt

    absent_state = wf.init_pipeline_state(
        content_type="main_service_page",
        keyword="industrial heat recovery",
        location="United Kingdom",
        analysis_date="2026-12-28",
    )
    a_id, a_name = wf._state_context_maps(absent_state)
    absent_prompt = wf.render_dynamic_prompt(l2_102_def, a_name, a_id)
    assert "ABSENT" in absent_prompt
    assert "Do NOT guess, estimate, or fabricate" in absent_prompt


def test_run_stage_gates_emit_insufficient_data_and_evidence_and_preserve_dry_run() -> None:
    bundle = wf.load_enterprise_bundle()
    called_fids: list[str] = []

    def _spy_exec(fdef: dict[str, Any], cfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
        called_fids.append(fdef["field_id"])
        return wf.synthesize_dry_run_value(fdef, st, prompt)

    # 1) Missing research_brief under enforce_research_gate=True blocks gated Stage 2 columns without calling LLM
    st_no_brief = wf.init_pipeline_state(
        content_type="landing_page_sales",
        keyword="custom metal fabrication",
        location="United Kingdom",
        analysis_date="2026-12-28",
    )
    res_l2 = wf.run_stage(
        2,
        st_no_brief,
        dry_run=False,
        executor=_spy_exec,
        max_workers=1,
        max_repair_attempts=0,
        use_batching=False,
        enforce_research_gate=True,
    )
    for gated_fid in ("L2-101", "L2-102", "L2-901", "L2-902"):
        assert gated_fid not in called_fids
        out_val = res_l2["state"]["fields"][gated_fid]
        out_str = json.dumps(out_val) if isinstance(out_val, dict) else str(out_val)
        assert "INSUFFICIENT_DATA" in out_str

    # 2) Missing first_party_evidence under enforce_evidence_gate=True blocks L4-904 deterministically
    called_l4: list[str] = []

    def _spy_l4(fdef: dict[str, Any], cfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
        called_l4.append(fdef["field_id"])
        return wf.synthesize_dry_run_value(fdef, st, prompt)

    st_no_ev = wf.init_pipeline_state(
        content_type="landing_page_sales",
        keyword="custom metal fabrication",
        location="United Kingdom",
        analysis_date="2026-12-28",
        initial_inputs={"first_party_evidence": []},
    )
    res_l4 = wf.run_stage(
        4,
        st_no_ev,
        dry_run=False,
        executor=_spy_l4,
        field_ids=["L4-904"],
        max_workers=1,
        max_repair_attempts=0,
        use_batching=False,
        enforce_evidence_gate=True,
    )
    assert "L4-904" not in called_l4
    assert res_l4["state"]["fields"]["L4-904"] == "INSUFFICIENT_EVIDENCE"

    # 3) Standard dry-run compatibility remains intact when gates are not enforced
    st_dry = wf.init_pipeline_state(
        content_type="landing_page_sales",
        keyword="custom metal fabrication",
        location="United Kingdom",
        analysis_date="2026-12-28",
    )
    res_dry_l2 = wf.run_stage(2, st_dry, dry_run=True)
    assert res_dry_l2["status"] == "PASS"
    assert bundle["fields_by_id"]["L2-102"]["field_id"] in res_dry_l2["state"]["fields"]


# ---------------------------------------------------------------------------
# Contract Runtime Enforcement: reads scoping, INSUFFICIENT_INPUT, schema, gates
# ---------------------------------------------------------------------------
def test_contract_reads_scoping_upstream_short_circuit_and_output_schema() -> None:
    contracted_l2_102 = {
        "field_id": "L2-102",
        "field_name": "serp_competitor_outline",
        "waterfall_level": 2,
        "output_type": "json",
        "execution_config": {"capability_tier": "reasoning_tier"},
        "input_contract": {
            "reads": [
                {"ref": "L1-001.value", "required": True},
                {"ref": "L2-101.intent", "required": True},
            ]
        },
        "output_contract": {
            "json_schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["status", "missing", "headings"],
                "properties": {
                    "status": {"type": "string", "enum": ["OK", "INSUFFICIENT_INPUT"]},
                    "missing": {"type": "array", "items": {"type": "string"}},
                    "headings": {"type": "array", "items": {"type": "string"}},
                },
            }
        },
        "system_instruction": {
            "role": "Outline competitor headings only from read inputs.",
            "rules": ["Cite only provided reads."],
            "output_rule": "Return JSON only.",
        },
        "dynamic_prompt": "Keyword: {{L1-001.value}}\nIntent: {{L2-101.intent}}",
    }

    ctx_id = {
        "L1-001": {"status": "OK", "missing": [], "value": "audit software"},
        "L2-101": {"status": "OK", "intent": "commercial_investigation"},
        "L1-905": {"secret_unrequested": "SHOULD_NOT_LEAK_TOKEN"},
    }
    ctx_name = {"__initial_inputs__": {}, "research_brief": {"leaked_competitor": "DO_NOT_LEAK"}}

    sys_txt = wf.render_system_instruction(contracted_l2_102, ctx_name, ctx_id)
    usr_txt = wf.render_dynamic_prompt(contracted_l2_102, ctx_name, ctx_id)
    assert isinstance(sys_txt, str)
    assert "SHOULD_NOT_LEAK_TOKEN" not in sys_txt
    assert "SHOULD_NOT_LEAK_TOKEN" not in usr_txt
    assert "DO_NOT_LEAK" not in usr_txt
    assert "audit software" in usr_txt
    assert "commercial_investigation" in usr_txt

    # output_contract.json_schema rejects missing required field / bad status / extra property
    bundle = wf.load_enterprise_bundle()
    bad_val = wf.validate_field_output(
        contracted_l2_102,
        {"status": "OK", "missing": [], "headings": ["H1"], "unexpected_key": 123},
        bundle["rules"],
    )
    assert bad_val["passed"] is False
    assert bad_val["hard_fail"] is True
    assert any(
        e["rule_id"] == "CONTRACT_OUTPUT_SCHEMA"
        for e in (bad_val.get("hard_failures") or []) + (bad_val.get("errors") or [])
    )

    ok_insufficient = wf.validate_field_output(
        contracted_l2_102,
        {"status": "INSUFFICIENT_INPUT", "missing": ["L2-101.intent"], "headings": []},
        bundle["rules"],
    )
    assert ok_insufficient["passed"] is True

    # Real run_stage short-circuits contracted column when upstream L2-101 returned INSUFFICIENT_INPUT
    st = wf.init_pipeline_state(
        content_type="landing_page_sales",
        keyword="audit software",
        location="United Kingdom",
        analysis_date="2026-12-28",
    )
    st["fields"]["L1-001"] = "audit software"
    st["fields"]["L2-101"] = {"status": "INSUFFICIENT_INPUT", "missing": ["research_brief.serp"], "intent": ""}

    # Inject contracted spec clone into bundle copy via monkeypatch on load_enterprise_bundle
    custom_bundle = json.loads(json.dumps(bundle))
    custom_bundle["fields_by_id"]["L2-102"] = contracted_l2_102
    custom_bundle["fields"] = [
        contracted_l2_102 if f["field_id"] == "L2-102" else f for f in custom_bundle["fields"]
    ]
    llm_calls: list[str] = []

    def _fail_if_called(*args: Any, **kwargs: Any) -> Any:
        llm_calls.append(args[0]["field_id"])
        return {}

    with mock.patch.object(wf, "load_enterprise_bundle", return_value=custom_bundle):
        res = wf.run_stage(
            2,
            st,
            dry_run=False,
            executor=_fail_if_called,
            field_ids=["L2-102"],
            max_workers=1,
            max_repair_attempts=0,
            use_batching=False,
        )
    assert llm_calls == []
    out_102 = res["state"]["fields"]["L2-102"]
    assert out_102["status"] == "INSUFFICIENT_INPUT"
    assert "L2-101.intent" in out_102["missing"]
    assert res["state"]["field_metadata"]["L2-102"]["execution_mode"] == "contract_insufficient_input"


def test_code_level_gates_l1_000_l4_909_and_l6_502(tmp_path: Path) -> None:
    bundle = wf.load_enterprise_bundle()
    brief = {"keyword": "cloud backup", "serp": {"organic": []}}
    brief_file = tmp_path / "l1_brief.json"
    brief_bytes = json.dumps(brief).encode("utf-8")
    brief_file.write_bytes(brief_bytes)
    expected_sha = hashlib.sha256(brief_bytes).hexdigest().lower()

    evidence = [{"type": "telemetry", "statement": "99.99% SLA over 12 months", "source": "internal_ops"}]
    st = wf.init_pipeline_state(
        content_type="landing_page_sales",
        keyword="cloud backup",
        location="United Kingdom",
        analysis_date="2026-12-28",
        initial_inputs={
            "site_url": "https://backup.example.co.uk",
            "first_party_evidence": evidence,
            "research_brief_path": str(brief_file),
            # Pretend caller tried to pre-approve publish via initial_inputs
            "human_review": {"approved_by": "auto-bot", "approved_at": "2026-12-28T00:00:00Z"},
        },
        allowed_base_dirs=[tmp_path],
    )

    # L1-000 copies provenance deterministically in code
    l1_out = wf.execute_deterministic_tool_node(bundle["fields_by_id"]["L1-000"], st)
    assert l1_out["first_party_evidence"] == evidence
    assert l1_out["research_brief_path"] == str(brief_file)
    assert l1_out["research_brief_sha256"] == expected_sha
    assert l1_out["site_url"] == "https://backup.example.co.uk"

    # L4-909 computes rhythm deterministically via waterfall-contracts/harness/rhythm.py
    prose = wf._build_varied_human_prose("cloud backup", "United Kingdom", "landing_page_sales", "Intro", min_words=250)
    st["fields"]["L4-901"] = prose
    l4_909_out = wf.execute_deterministic_tool_node(bundle["fields_by_id"]["L4-909"], st)
    assert l4_909_out["status"] == "OK"
    assert l4_909_out["passed"] is True
    assert l4_909_out["single_sentence_section_ratio"] == 0.0
    assert l4_909_out["sentence_len_std_words"] >= 4.0

    # L6-502 never emits READY / PUBLISHED / APPROVED_FOR_PUBLISH and clears human approval fields
    st["fields"]["L4-301"] = "Cloud Backup Services UK"
    st["fields"]["L4-302"] = "Verified UK cloud backup with 99.99% SLA."
    st["fields"]["L4-303"] = "cloud-backup-uk"
    l6_502_out = wf.execute_deterministic_tool_node(bundle["fields_by_id"]["L6-502"], st)
    assert l6_502_out["publish_status"] == "AWAITING_HUMAN_REVIEW"
    assert l6_502_out["human_review"]["required"] is True
    assert l6_502_out["human_review"]["approved_by"] == ""
    assert l6_502_out["human_review"]["approved_at"] == ""


# ---------------------------------------------------------------------------
# W6: Direct Anthropic generation settings + W5 direct usage & cost budget
# ---------------------------------------------------------------------------
def test_w6_direct_anthropic_preserves_temp_top_p_and_clamps_max_tokens() -> None:
    wf.clear_depleted_models()
    wf.reset_direct_budget()
    captured: list[dict[str, Any]] = []

    def _fake_open(req: Any, timeout: float | None = None) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        captured.append(body)
        return _FakeHTTPResp(
            b'{"content":[{"type":"text","text":"{\\"ok\\":true}"}],"usage":{"input_tokens":100,"output_tokens":20}}'
        )

    with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-ant-test-unit"}, clear=False):
        with mock.patch("urllib.request.urlopen", side_effect=_fake_open):
            # Case A: small max_tokens=512 must NOT be forced >= 8192; temp + top_p preserved
            wf._invoke_proxy_model(
                "direct://in-project",
                None,
                {
                    "model": "claude-3-5-sonnet-20241022",
                    "temperature": 0.25,
                    "top_p": 0.85,
                    "max_tokens": 512,
                    "messages": [
                        {"role": "system", "content": "Be concise."},
                        {"role": "user", "content": "Say ok."},
                    ],
                },
                run_id="run-w6-a",
            )
            # Case B: oversized max_tokens=16384 clamped to 4096 for claude-3-haiku
            wf._invoke_proxy_model(
                "direct://in-project",
                None,
                {
                    "model": "claude-3-haiku-20240307",
                    "temperature": 0.15,
                    "top_p": 0.7,
                    "max_tokens": 16384,
                    "messages": [{"role": "user", "content": "Say ok."}],
                },
                run_id="run-w6-b",
            )

    assert len(captured) == 2
    assert captured[0]["temperature"] == pytest.approx(0.25)
    assert captured[0]["top_p"] == pytest.approx(0.85)
    assert captured[0]["max_tokens"] == 512

    assert captured[1]["temperature"] == pytest.approx(0.15)
    assert captured[1]["top_p"] == pytest.approx(0.7)
    assert captured[1]["max_tokens"] == 4096


def test_w5_direct_mode_cost_tracking_and_budget_cap_fail_closed() -> None:
    wf.clear_depleted_models()
    run_id = "run-w5-budget-test"
    wf.reset_direct_budget(run_id=run_id)
    calls_made = 0

    def _fake_open(req: Any, timeout: float | None = None) -> _FakeHTTPResp:
        nonlocal calls_made
        calls_made += 1
        if "anthropic.com" in req.full_url:
            return _FakeHTTPResp(
                b'{"content":[{"type":"text","text":"ok"}],"usage":{"input_tokens":1000,"output_tokens":500}}'
            )
        return _FakeHTTPResp(
            b'{"choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":1000,"completion_tokens":500}}'
        )

    with mock.patch.dict(
        os.environ,
        {
            "ANTHROPIC_API_KEY": "sk-ant-test-unit",
            "OPENAI_API_KEY": "sk-oai-test-unit",
            "WATERFALL_MAX_RUN_COST_USD": "0.02",
        },
        clear=False,
    ):
        with mock.patch("urllib.request.urlopen", side_effect=_fake_open):
            wf._invoke_proxy_model(
                "direct://in-project",
                None,
                {"model": "claude-3-5-sonnet-20241022", "messages": [{"role": "user", "content": "hi"}]},
                run_id=run_id,
            )
            wf._invoke_proxy_model(
                "direct://in-project",
                None,
                {"model": "gpt-4.1", "messages": [{"role": "user", "content": "hi"}]},
                run_id=run_id,
            )

        snap = wf.get_direct_budget_usage(run_id=run_id)
        assert snap["max_run_budget_usd"] == pytest.approx(0.02)
        assert snap["run"]["calls"] == 2
        assert snap["run"]["input_tokens"] == 2000
        assert snap["run"]["output_tokens"] == 1000
        assert snap["run"]["providers"]["anthropic"]["calls"] == 1
        assert snap["run"]["providers"]["openai"]["calls"] == 1
        assert snap["run"]["spent_usd"] > 0.01

        # Lower WATERFALL_MAX_RUN_COST_USD below spent_usd -> must fail closed before network call
        with mock.patch.dict(os.environ, {"WATERFALL_MAX_RUN_COST_USD": "0.005"}, clear=False):
            with mock.patch("urllib.request.urlopen", side_effect=_fake_open):
                with pytest.raises(wf.DirectBudgetExceededError):
                    wf._invoke_proxy_model(
                        "direct://in-project",
                        None,
                        {"model": "gpt-4.1", "messages": [{"role": "user", "content": "blocked"}]},
                        run_id=run_id,
                    )
        assert calls_made == 2
