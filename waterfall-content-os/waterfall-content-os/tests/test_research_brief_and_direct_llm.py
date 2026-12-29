#!/usr/bin/env python3
"""
Tests for W2 (research-brief gs:// + local path security + runtime gates + L1-000/L4-909),
W5 (direct://in-project spend & request cap guardrails), and
W6 (direct Anthropic temperature/top_p preservation and max_tokens clamping).
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
import urllib.request
from pathlib import Path
from typing import Any
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
WATERFALL_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = WATERFALL_ROOT / "scripts"


def _load_runner():
    mod_name = "run_enterprise_waterfall_7stage_under_test"
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    path = SCRIPTS_DIR / "run_enterprise_waterfall_7stage.py"
    spec = importlib.util.spec_from_file_location(mod_name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


class _FakeHttpResponse(io.BytesIO):
    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


def _sample_complete_brief(keyword: str = "industrial heat pumps") -> dict[str, Any]:
    return {
        "schema_version": "4.8",
        "keyword": keyword,
        "own_domain": "acme-thermal.co.uk",
        "country": "gb",
        "data_completeness": {
            "serp": True,
            "competitor_pages": True,
            "owned_metrics": True,
            "ai_citations": True,
        },
        "serp": {
            "engines": {
                "google": [
                    {
                        "position": 1,
                        "title": "UNIQUE_SERP_MARKER_42 Commercial Heat Pump Guide",
                        "url": "https://example.org/heat-pump-guide",
                    }
                ]
            },
            "people_also_ask": ["How efficient are commercial heat pumps in winter?"],
            "related_searches": ["industrial air-to-water heat pump sizing"],
        },
        "own": {
            "positions": {"google": 4},
            "ranking_url": "https://acme-thermal.co.uk/industrial-heat-pumps",
            "search_console": {"clicks": 320, "impressions": 9400, "avg_position": 4.2},
            "ai_feature_clicks": 41,
        },
        "competitors": [
            {"url": "https://rival-hvac.example/guide", "word_count": 2400, "h2_count": 8}
        ],
        "benchmark": {"median_word_count": 2200},
        "gaps": [{"topic": "COP seasonal performance factor at -5C", "priority": "high"}],
        "ai_citations": {"perplexity": {"own_cited": True, "cited_domains": ["acme-thermal.co.uk"]}},
        "missing_data": [],
        "missing_data_map": {},
    }


class TestResearchBriefLoadingAndSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_runner()

    def test_gs_uri_brief_loaded_via_gcs_reader_and_sha_verified(self) -> None:
        brief = _sample_complete_brief("commercial heat pump retrofit")
        raw_bytes = json.dumps(brief, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        expected_sha = hashlib.sha256(raw_bytes).hexdigest()

        calls_two_arg: list[tuple[str, str]] = []

        def _reader_two(bucket: str, obj: str) -> bytes:
            calls_two_arg.append((bucket, obj))
            return raw_bytes

        loaded = self.runner.load_research_brief(
            {
                "research_brief_path": "gs://search-silo-briefs/acme-thermal.co.uk/brief.json",
                "research_brief_sha256": expected_sha,
            },
            gcs_reader=_reader_two,
        )
        self.assertEqual(calls_two_arg, [("search-silo-briefs", "acme-thermal.co.uk/brief.json")])
        self.assertEqual(loaded["keyword"], "commercial heat pump retrofit")
        self.assertEqual(loaded["serp"]["engines"]["google"][0]["title"], "UNIQUE_SERP_MARKER_42 Commercial Heat Pump Guide")

        # Also support single-arg (gs_uri,) stub signature
        calls_one_arg: list[str] = []

        def _reader_one(gs_uri: str) -> bytes:
            calls_one_arg.append(gs_uri)
            return raw_bytes

        loaded_one = self.runner.load_research_brief(
            {"research_brief_path": "gs://search-silo-briefs/acme/brief.json"},
            gcs_fetcher=_reader_one,
        )
        self.assertEqual(calls_one_arg, ["gs://search-silo-briefs/acme/brief.json"])
        self.assertEqual(loaded_one["own_domain"], "acme-thermal.co.uk")

        # Tampered sha256 must raise ValueError
        with self.assertRaises(ValueError):
            self.runner.load_research_brief(
                {
                    "research_brief_path": "gs://search-silo-briefs/acme/brief.json",
                    "research_brief_sha256": "0" * 64,
                },
                gcs_reader=_reader_two,
            )

    def test_gs_uri_brief_loaded_via_google_cloud_storage_adc_stub(self) -> None:
        brief = _sample_complete_brief("adc brief keyword")
        payload_bytes = json.dumps(brief, indent=2, ensure_ascii=False).encode("utf-8")
        canon_sha = hashlib.sha256(
            json.dumps(brief, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()

        class _FakeBlob:
            def download_as_bytes(self) -> bytes:
                return payload_bytes

        class _FakeBucket:
            def blob(self, name: str) -> _FakeBlob:
                assert name == "site/adc-brief.json"
                return _FakeBlob()

        class _FakeStorageClient:
            def bucket(self, name: str) -> _FakeBucket:
                assert name == "adc-brief-bucket"
                return _FakeBucket()

        fake_storage = types.ModuleType("google.cloud.storage")
        fake_storage.Client = _FakeStorageClient  # type: ignore[attr-defined]
        fake_google_cloud = types.ModuleType("google.cloud")
        fake_google_cloud.storage = fake_storage  # type: ignore[attr-defined]
        fake_google = types.ModuleType("google")
        fake_google.cloud = fake_google_cloud  # type: ignore[attr-defined]

        with mock.patch.dict(
            os.environ,
            {"GCS_ACCESS_TOKEN": "", "GOOGLE_OAUTH_ACCESS_TOKEN": "", "CLOUDSDK_AUTH_ACCESS_TOKEN": ""},
            clear=False,
        ):
            with mock.patch.object(self.runner, "_fetch_gcp_access_token", return_value=None):
                with mock.patch.dict(
                    sys.modules,
                    {"google": fake_google, "google.cloud": fake_google_cloud, "google.cloud.storage": fake_storage},
                ):
                    loaded = self.runner.load_research_brief(
                        {
                            "research_brief_path": "gs://adc-brief-bucket/site/adc-brief.json",
                            "research_brief_sha256": canon_sha,
                        }
                    )
        self.assertEqual(loaded["keyword"], "adc brief keyword")

    def test_local_path_traversal_and_outside_dir_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as allowed_tmp, tempfile.TemporaryDirectory() as outside_tmp:
            allowed_dir = Path(allowed_tmp)
            outside_dir = Path(outside_tmp)
            inside_file = allowed_dir / "brief.json"
            outside_file = outside_dir / "secret.json"
            inside_file.write_text(json.dumps({"keyword": "ok", "missing_data": []}), encoding="utf-8")
            outside_file.write_text(json.dumps({"keyword": "secret"}), encoding="utf-8")

            # Valid path inside allowed base directory succeeds
            loaded = self.runner.load_research_brief(
                {"research_brief_path": str(inside_file)},
                allowed_local_dirs=[allowed_dir],
            )
            self.assertEqual(loaded["keyword"], "ok")

            # Path outside allowed directory, traversal '..', '~', and http:// scheme must raise ValueError
            bad_paths = [
                str(outside_file),
                str(allowed_dir / ".." / outside_dir.name / "secret.json"),
                "../secret.json",
                "~/secret.json",
                "http://169.254.169.254/latest/meta-data/",
                "file:///etc/passwd",
            ]
            for bad_path in bad_paths:
                with self.subTest(bad_path=bad_path):
                    with self.assertRaises(ValueError):
                        self.runner.load_research_brief(
                            {"research_brief_path": bad_path},
                            allowed_local_dirs=[allowed_dir],
                        )


class TestPromptInjectionAndRuntimeGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_runner()
        cls.bundle = cls.runner.load_enterprise_bundle()

    def test_render_dynamic_prompt_l2_102_injects_research_brief_and_never_tells_to_infer(self) -> None:
        l2_102 = self.bundle["fields_by_id"]["L2-102"]
        brief = _sample_complete_brief("industrial heat pumps")
        state = {
            "keyword": "industrial heat pumps",
            "location": "United Kingdom",
            "content_type": "main_service_page",
            "fields": {"L1-000": {"site_url": "https://acme-thermal.co.uk"}},
            "fields_by_name": {},
            "initial_inputs": {
                "site_url": "https://acme-thermal.co.uk",
                "research_brief": brief,
            },
        }
        # Two-argument call (fdef, state)
        prompt_from_state = self.runner.render_dynamic_prompt(l2_102, state)
        self.assertIn("RESEARCH BRIEF", prompt_from_state)
        self.assertIn("UNIQUE_SERP_MARKER_42", prompt_from_state)
        self.assertIn("https://rival-hvac.example/guide", prompt_from_state)
        self.assertIn("COP seasonal performance factor at -5C", prompt_from_state)
        self.assertNotIn("infer missing", prompt_from_state.lower())

        # Three-argument call via _state_context_maps
        ctx_id, ctx_name = self.runner._state_context_maps(state)
        self.assertIn("research_brief", ctx_name)
        self.assertIn("initial_inputs", ctx_name)
        prompt_from_maps = self.runner.render_dynamic_prompt(l2_102, ctx_name, ctx_id)
        self.assertIn("UNIQUE_SERP_MARKER_42", prompt_from_maps)
        self.assertIn("RESEARCH BRIEF", prompt_from_maps)

        # Without brief: warns RESEARCH BRIEF STATUS: ABSENT and tells model to emit INSUFFICIENT_DATA, never infer
        no_brief_prompt = self.runner.render_dynamic_prompt(
            l2_102,
            {"keyword": "industrial heat pumps", "location": "United Kingdom", "fields": {}, "fields_by_name": {}},
        )
        self.assertIn("RESEARCH BRIEF STATUS: ABSENT", no_brief_prompt)
        self.assertIn("INSUFFICIENT_DATA", no_brief_prompt)
        self.assertNotIn("please infer", no_brief_prompt.lower())

    def test_gated_stage_without_brief_emits_insufficient_data_with_zero_llm_calls_on_gated_fields(self) -> None:
        state = self.runner.init_pipeline_state(
            content_type="main_service_page",
            keyword="commercial heat pump installation",
            location="United Kingdom",
        )
        called_fids: list[str] = []

        def _spy_exec(fdef: dict[str, Any], mcfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
            called_fids.append(fdef["field_id"])
            return self.runner.synthesize_dry_run_value(fdef, st, prompt)

        res = self.runner.run_stage(
            2,
            state,
            dry_run=False,
            executor=_spy_exec,
            max_workers=1,
            max_repair_attempts=0,
            use_batching=False,
            enforce_research_gate=True,
        )
        self.assertEqual(res["status"], "FAIL")
        gated_stage2 = ("L2-101", "L2-102", "L2-901", "L2-902")
        for fid in gated_stage2:
            val = res["stage_fields"][fid]
            self.assertEqual(val.get("status"), "INSUFFICIENT_DATA", f"{fid} should emit INSUFFICIENT_DATA: {val}")
            self.assertEqual(val.get("gate_status"), "INSUFFICIENT_DATA")
            self.assertNotIn(fid, called_fids, f"{fid} must not invoke LLM when brief is missing")
        # Non-gated column in Stage 2 (e.g. L2-903) still executes normally
        self.assertIn("L2-903", called_fids)

    def test_gated_stage_with_gs_brief_stub_injects_prompt_or_blocks_on_missing_data(self) -> None:
        # Case 1: Incomplete gs:// brief (missing_data flags no Search Console & no SERP) -> INSUFFICIENT_DATA
        partial_brief = {
            "schema_version": "4.8",
            "keyword": "commercial heat pump installation",
            "data_completeness": {"serp": False, "owned_metrics": False},
            "own": {},
            "missing_data": ["no successful SERP snapshot recorded for this keyword", "no Search Console rows for this keyword"],
        }
        state_partial = self.runner.init_pipeline_state(
            content_type="main_service_page",
            keyword="commercial heat pump installation",
            location="United Kingdom",
            initial_inputs={"research_brief_path": "gs://briefs-bucket/acme/partial.json"},
            gcs_reader=lambda b, o: json.dumps(partial_brief).encode("utf-8"),
        )
        called_partial: list[str] = []

        def _spy_partial(fdef: dict[str, Any], mcfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
            called_partial.append(fdef["field_id"])
            return self.runner.synthesize_dry_run_value(fdef, st, prompt)

        res_partial = self.runner.run_stage(
            2,
            state_partial,
            dry_run=False,
            executor=_spy_partial,
            max_workers=1,
            max_repair_attempts=0,
            use_batching=False,
            gcs_reader=lambda b, o: json.dumps(partial_brief).encode("utf-8"),
        )
        for fid in ("L2-101", "L2-102", "L2-901", "L2-902"):
            self.assertEqual(res_partial["stage_fields"][fid].get("status"), "INSUFFICIENT_DATA")
            self.assertNotIn(fid, called_partial)

        # Case 2: Complete gs:// brief -> prompts receive UNIQUE_SERP_MARKER_42 and Stage 2 passes
        full_brief = _sample_complete_brief("commercial heat pump installation")
        state_full = self.runner.init_pipeline_state(
            content_type="main_service_page",
            keyword="commercial heat pump installation",
            location="United Kingdom",
            initial_inputs={"research_brief_path": "gs://briefs-bucket/acme/full.json"},
            gcs_reader=lambda b, o: json.dumps(full_brief).encode("utf-8"),
        )
        seen_prompts: dict[str, str] = {}

        def _spy_full(fdef: dict[str, Any], mcfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
            seen_prompts[fdef["field_id"]] = prompt
            return self.runner.synthesize_dry_run_value(fdef, st, prompt)

        res_full = self.runner.run_stage(
            2,
            state_full,
            dry_run=False,
            executor=_spy_full,
            max_workers=1,
            max_repair_attempts=0,
            use_batching=False,
            enforce_research_gate=True,
            gcs_reader=lambda b, o: json.dumps(full_brief).encode("utf-8"),
        )
        self.assertEqual(res_full["status"], "PASS")
        for fid in ("L2-101", "L2-102", "L2-901", "L2-902"):
            self.assertIn("UNIQUE_SERP_MARKER_42", seen_prompts.get(fid, ""))

    def test_l4_904_evidence_gate_and_l1_000_and_l4_909_deterministic_code(self) -> None:
        brief = _sample_complete_brief("industrial heat pumps")
        raw_bytes = json.dumps(brief, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        brief_sha = hashlib.sha256(raw_bytes).hexdigest()

        state = self.runner.init_pipeline_state(
            content_type="main_service_page",
            keyword="industrial heat pumps",
            location="United Kingdom",
            initial_inputs={
                "first_party_evidence": [],
                "research_brief_path": "gs://briefs/acme/brief.json",
                "research_brief_sha256": brief_sha,
                "site_url": "https://acme-thermal.co.uk",
                "research_brief": brief,
            },
        )
        # Verify L1-000 deterministically copies provenance fields in code
        l1_res = self.runner.run_stage(1, state, dry_run=True, field_ids=["L1-000"])
        l1_000 = l1_res["stage_fields"]["L1-000"]
        self.assertEqual(l1_000["first_party_evidence"], [])
        self.assertEqual(l1_000["research_brief_path"], "gs://briefs/acme/brief.json")
        self.assertEqual(l1_000["research_brief_sha256"], brief_sha)
        self.assertEqual(l1_000["site_url"], "https://acme-thermal.co.uk")

        # Verify L4-904 emits INSUFFICIENT_EVIDENCE and L4-909 uses deterministic rhythm code
        for pid in ("L4-901", "L4-902", "L4-903", "L4-905", "L4-906"):
            state["fields"][pid] = self.runner._build_varied_human_prose(
                "industrial heat pumps", "United Kingdom", "main_service_page", pid, min_words=620
            )
        called_l4: list[str] = []

        def _spy_l4(fdef: dict[str, Any], mcfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
            called_l4.append(fdef["field_id"])
            return self.runner.synthesize_dry_run_value(fdef, st, prompt)

        l4_res = self.runner.run_stage(
            4,
            state,
            dry_run=False,
            executor=_spy_l4,
            field_ids=["L4-904", "L4-909"],
            enforce_evidence_gate=True,
            max_workers=1,
            use_batching=False,
        )
        self.assertEqual(l4_res["stage_fields"]["L4-904"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(called_l4, [], "Neither L4-904 (gated) nor L4-909 (code tool) may call LLM")
        l4_909 = l4_res["stage_fields"]["L4-909"]
        self.assertEqual(l4_909["execution_tool"], "deterministic_code")
        self.assertTrue(l4_909["passed"])
        self.assertEqual(len(l4_909["items"]), 5)


class TestDirectAnthropicAndBudgetCaps(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_runner()

    def setUp(self) -> None:
        self.runner.clear_depleted_models()
        self.runner.reset_direct_budget()

    def tearDown(self) -> None:
        self.runner.clear_depleted_models()
        self.runner.reset_direct_budget()

    def test_direct_anthropic_preserves_temperature_top_p_and_clamps_max_tokens(self) -> None:
        captured: list[dict[str, Any]] = []

        def _fake_open(req: urllib.request.Request, timeout: Any = None) -> _FakeHttpResponse:
            captured.append(json.loads(req.data.decode("utf-8")))
            return _FakeHttpResponse(
                b'{"content":[{"type":"text","text":"{\\"ok\\":true}"}],"usage":{"input_tokens":100,"output_tokens":20}}'
            )

        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-ant-test"}, clear=False):
            with mock.patch("urllib.request.urlopen", side_effect=_fake_open):
                # 1) Explicit low temperature=0.0, top_p=0.85, max_tokens=256 must NOT be dropped or forced >= 8192
                self.runner._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    {
                        "model": "claude-sonnet-5-6",
                        "temperature": 0.0,
                        "top_p": 0.85,
                        "max_tokens": 256,
                        "messages": [{"role": "user", "content": "Judge this"}],
                    },
                    run_id="w6-case-1",
                )
                self.assertEqual(captured[-1]["temperature"], 0.0)
                self.assertEqual(captured[-1]["top_p"], 0.85)
                self.assertEqual(captured[-1]["max_tokens"], 256)

                # 2) Nested generation_config fallback + model ceiling clamping
                self.runner._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    {
                        "model": "claude-3-haiku-20240307",
                        "generation_config": {"temperature": 0.42, "top_p": 0.91, "max_tokens": 99999},
                        "messages": [{"role": "user", "content": "Clamp haiku"}],
                    },
                    run_id="w6-case-2",
                )
                self.assertAlmostEqual(captured[-1]["temperature"], 0.42)
                self.assertAlmostEqual(captured[-1]["top_p"], 0.91)
                self.assertEqual(captured[-1]["max_tokens"], 4096)

                # 3) Claude 3.5 clamps to 8192; Claude Opus 4 clamps to 32000; Sonnet 5.6 clamps to 64000
                self.runner._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    {"model": "claude-3-5-sonnet-20241022", "max_tokens": 20000, "messages": [{"role": "user", "content": "a"}]},
                    run_id="w6-case-3",
                )
                self.assertEqual(captured[-1]["max_tokens"], 8192)

                self.runner._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    {"model": "claude-opus-4-6", "max_tokens": 50000, "messages": [{"role": "user", "content": "b"}]},
                    run_id="w6-case-4",
                )
                self.assertEqual(captured[-1]["max_tokens"], 32000)

                self.runner._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    {"model": "claude-sonnet-5-6", "max_tokens": 999999, "messages": [{"role": "user", "content": "c"}]},
                    run_id="w6-case-5",
                )
                self.assertEqual(captured[-1]["max_tokens"], 64000)

    def test_direct_provider_local_spend_and_request_caps_block_overspend(self) -> None:
        http_calls = 0

        def _fake_expensive_open(req: urllib.request.Request, timeout: Any = None) -> _FakeHttpResponse:
            nonlocal http_calls
            http_calls += 1
            return _FakeHttpResponse(
                json.dumps(
                    {
                        "content": [{"type": "text", "text": "ok"}],
                        # 10,000 input ($15/1M -> $0.15) + 1,000 output ($75/1M -> $0.075) = $0.225 on claude-opus-
                        "usage": {"input_tokens": 10000, "output_tokens": 1000},
                    }
                ).encode("utf-8")
            )

        # 1) Per-run USD cap ($0.30): 1st call spends $0.225, 2nd call would reach $0.45 -> DirectBudgetExceededError before HTTP
        with mock.patch.dict(
            os.environ,
            {
                "ANTHROPIC_API_KEY": "sk-ant-test",
                "WATERFALL_MAX_RUN_BUDGET_USD": "0.30",
                "WATERFALL_MAX_RUN_REQUESTS": "50",
            },
            clear=False,
        ):
            with mock.patch("urllib.request.urlopen", side_effect=_fake_expensive_open):
                with mock.patch("time.sleep") as mock_sleep:
                    self.runner._invoke_proxy_model(
                        "direct://in-project",
                        None,
                        {"model": "claude-opus-5-6", "messages": [{"role": "user", "content": "first"}]},
                        run_id="budget-run-1",
                        max_retries=3,
                    )
                    # Estimate payload alone is tiny, wait — 1st call recorded $0.225, wait: spent ($0.225) + est_min < $0.30?
                    # Force 2nd huge payload OR lower cap check after 2nd call: verify a payload whose min cost pushes > $0.30 OR 3rd call
                    big_text = "x" * 30000  # ~7500 tokens * $15/1M = $0.1125 -> $0.225 + $0.1125 > $0.30
                    with self.assertRaises(self.runner.DirectBudgetExceededError):
                        self.runner._invoke_proxy_model(
                            "direct://in-project",
                            None,
                            {"model": "claude-opus-5-6", "messages": [{"role": "user", "content": big_text}]},
                            run_id="budget-run-1",
                            max_retries=3,
                        )
                    mock_sleep.assert_not_called()
        self.assertEqual(http_calls, 1)
        snap = self.runner.get_direct_budget_usage(run_id="budget-run-1")
        self.assertEqual(snap["run"]["calls"], 1)
        self.assertGreaterEqual(snap["run"]["spent_usd"], 0.22)

        # 2) Cumulative per-caller USD cap across distinct run_ids
        self.runner.reset_direct_budget()
        http_calls = 0
        with mock.patch.dict(
            os.environ,
            {
                "ANTHROPIC_API_KEY": "sk-ant-test",
                "LLM_PROXY_CALLER_SERVICE": "cumulative-caller-test",
                "WATERFALL_MAX_RUN_BUDGET_USD": "5.0",
                "WATERFALL_MAX_CALLER_BUDGET_USD": "0.20",
            },
            clear=False,
        ):
            with mock.patch("urllib.request.urlopen", side_effect=_fake_expensive_open):
                # Call in run A spends $0.225 (already > $0.20 caller cap)
                self.runner._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    {"model": "claude-opus-5-6", "messages": [{"role": "user", "content": "run A"}]},
                    run_id="run-A",
                )
                # Next call in brand-new run B must be blocked by cumulative caller cap!
                with self.assertRaises(self.runner.DirectBudgetExceededError):
                    self.runner._invoke_proxy_model(
                        "direct://in-project",
                        None,
                        {"model": "claude-opus-5-6", "messages": [{"role": "user", "content": "run B"}]},
                        run_id="run-B",
                    )
        self.assertEqual(http_calls, 1)

        # 3) Per-run & cumulative request count caps block overspend even on cheap calls
        self.runner.reset_direct_budget()
        http_calls = 0
        with mock.patch.dict(
            os.environ,
            {
                "ANTHROPIC_API_KEY": "sk-ant-test",
                "LLM_PROXY_CALLER_SERVICE": "req-cap-caller",
                "WATERFALL_MAX_RUN_BUDGET_USD": "50.0",
                "WATERFALL_MAX_RUN_REQUESTS": "2",
                "WATERFALL_MAX_CALLER_REQUESTS": "3",
            },
            clear=False,
        ):
            with mock.patch("urllib.request.urlopen", side_effect=_fake_expensive_open):
                self.runner._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    {"model": "claude-haiku-5-5", "messages": [{"role": "user", "content": "1"}]},
                    run_id="req-run-1",
                )
                self.runner._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    {"model": "claude-haiku-5-5", "messages": [{"role": "user", "content": "2"}]},
                    run_id="req-run-1",
                )
                # 3rd call in same run hits per-run request cap (2)
                with self.assertRaises(self.runner.DirectBudgetExceededError):
                    self.runner._invoke_proxy_model(
                        "direct://in-project",
                        None,
                        {"model": "claude-haiku-5-5", "messages": [{"role": "user", "content": "3"}]},
                        run_id="req-run-1",
                    )
                # Different run_id gets 1 call (total caller calls = 3), then 2nd call hits cumulative caller request cap (3)
                self.runner._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    {"model": "claude-haiku-5-5", "messages": [{"role": "user", "content": "4"}]},
                    run_id="req-run-2",
                )
                with self.assertRaises(self.runner.DirectBudgetExceededError):
                    self.runner._invoke_proxy_model(
                        "direct://in-project",
                        None,
                        {"model": "claude-haiku-5-5", "messages": [{"role": "user", "content": "5"}]},
                        run_id="req-run-2",
                    )
        self.assertEqual(http_calls, 3)


if __name__ == "__main__":
    unittest.main()
