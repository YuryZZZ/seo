"""Tests for W2 (Search-Silo research brief handshake & gates) and W6 (Direct Anthropic payload preservation)."""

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
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
RUNNER_PATH = SCRIPTS_DIR / "run_enterprise_waterfall_7stage.py"


def _load_runner() -> Any:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    spec = importlib.util.spec_from_file_location("wf_runner_brief_direct_llm", str(RUNNER_PATH))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {RUNNER_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sample_brief(marker: str = "BRIEF-MARKER-W2") -> dict[str, Any]:
    return {
        "schema_version": "4.8",
        "keyword": "industrial heat pump engineering",
        "own_domain": "thermaflow.co.uk",
        "country": "gb",
        "marker": marker,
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
                        "url": "https://competitor-a.co.uk/heat-pumps",
                        "domain": "competitor-a.co.uk",
                        "title": f"Industrial Heat Pumps {marker}",
                    }
                ]
            },
            "people_also_ask": ["How much does an industrial heat pump save?"],
            "related_searches": ["commercial heat pump roi uk"],
        },
        "own": {
            "positions": {"google": 4},
            "ranking_url": "https://thermaflow.co.uk/industrial-heat-pumps",
            "search_console": {"clicks": 412, "impressions": 9850, "avg_position": 4.2},
            "ai_feature_clicks": 37,
        },
        "competitors": [
            {
                "domain": "competitor-a.co.uk",
                "best_position": 1,
                "url": "https://competitor-a.co.uk/heat-pumps",
                "word_count": 2400,
                "h2_count": 8,
            }
        ],
        "benchmark": {"median_word_count": 2400, "median_h2_count": 8},
        "gaps": ["Competitors lack COP telemetry tables at -5C ambient"],
        "ai_citations": {"perplexity": {"own_cited": True, "cited_domains": ["thermaflow.co.uk"]}},
        "missing_data": [],
    }


class TestResearchBriefLoaderAndSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_runner()

    def test_load_research_brief_gs_uri_via_gcs_reader_and_gcs_client(self) -> None:
        brief = _sample_brief("GCS-READER-OK")
        raw = json.dumps(brief, indent=2).encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()

        seen_two_arg: list[tuple[str, str]] = []

        def _two_arg_reader(bucket: str, obj: str) -> bytes:
            seen_two_arg.append((bucket, obj))
            return raw

        loaded = self.runner.load_research_brief(
            {
                "research_brief_path": "gs://brief-bucket/thermaflow/heat-pump.json",
                "research_brief_sha256": digest,
            },
            gcs_reader=_two_arg_reader,
        )
        self.assertEqual(seen_two_arg, [("brief-bucket", "thermaflow/heat-pump.json")])
        self.assertEqual(loaded, brief)

        # Single-argument gcs_reader(gs_uri) returning str is also supported
        seen_one_arg: list[str] = []

        def _one_arg_reader(gs_uri: str) -> str:
            seen_one_arg.append(gs_uri)
            return raw.decode("utf-8")

        loaded_one = self.runner.load_research_brief(
            {"research_brief_path": "gs://brief-bucket/thermaflow/heat-pump.json"},
            gcs_reader=_one_arg_reader,
        )
        self.assertEqual(seen_one_arg, ["gs://brief-bucket/thermaflow/heat-pump.json"])
        self.assertEqual(loaded_one["marker"], "GCS-READER-OK")

        # Missing GCS object returns structured missing_data
        def _missing_reader(bucket: str, obj: str) -> bytes:
            raise FileNotFoundError(f"gs://{bucket}/{obj}")

        missing_res = self.runner.load_research_brief(
            {"research_brief_path": "gs://brief-bucket/missing.json"},
            gcs_reader=_missing_reader,
        )
        self.assertIsInstance(missing_res, dict)
        self.assertTrue(any("research_brief_path not found" in str(m) for m in missing_res["missing_data"]))

        # SHA-256 mismatch raises ValueError
        with self.assertRaises(ValueError):
            self.runner.load_research_brief(
                {
                    "research_brief_path": "gs://brief-bucket/thermaflow/heat-pump.json",
                    "research_brief_sha256": "a" * 64,
                },
                gcs_reader=_two_arg_reader,
            )

        # Default google.cloud.storage.Client path when no hook is passed
        fake_blob = mock.MagicMock()
        fake_blob.download_as_bytes.return_value = raw
        fake_bucket = mock.MagicMock()
        fake_bucket.blob.return_value = fake_blob
        fake_client = mock.MagicMock()
        fake_client.bucket.return_value = fake_bucket
        fake_storage = types.SimpleNamespace(Client=mock.MagicMock(return_value=fake_client))
        fake_gc = types.SimpleNamespace(storage=fake_storage)
        with mock.patch.dict(
            os.environ,
            {
                "VERTEX_ACCESS_TOKEN": "",
                "GCS_ACCESS_TOKEN": "",
                "GOOGLE_OAUTH_ACCESS_TOKEN": "",
                "CLOUDSDK_AUTH_ACCESS_TOKEN": "",
            },
            clear=False,
        ), mock.patch.object(
            self.runner, "_fetch_gcp_access_token", return_value=""
        ), mock.patch.dict(
            sys.modules, {"google.cloud": fake_gc, "google.cloud.storage": fake_storage}
        ):
            loaded_client = self.runner.load_research_brief(
                {"research_brief_path": "gs://brief-bucket/thermaflow/heat-pump.json"}
            )
        self.assertEqual(loaded_client["marker"], "GCS-READER-OK")
        fake_client.bucket.assert_called_once_with("brief-bucket")
        fake_bucket.blob.assert_called_once_with("thermaflow/heat-pump.json")
        fake_blob.download_as_bytes.assert_called_once()

    def test_load_research_brief_rejects_traversal_and_restricts_base_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as allowed_dir, tempfile.TemporaryDirectory() as outside_dir:
            allowed = Path(allowed_dir)
            outside = Path(outside_dir)
            brief = _sample_brief("LOCAL-SAFE")
            raw = json.dumps(brief).encode("utf-8")
            digest = hashlib.sha256(raw).hexdigest()

            valid_path = allowed / "brief.json"
            valid_path.write_bytes(raw)
            outside_path = outside / "outside.json"
            outside_path.write_bytes(raw)

            # Allowed via explicit allowed_base_dirs
            loaded = self.runner.load_research_brief(
                {"research_brief_path": str(valid_path), "research_brief_sha256": digest},
                allowed_base_dirs=[allowed],
            )
            self.assertEqual(loaded["marker"], "LOCAL-SAFE")

            # Traversal and arbitrary system paths rejected
            for bad_path in (
                "../../etc/passwd",
                "/etc/passwd",
                r"C:\Windows\System32\drivers\etc\hosts",
                str(allowed / ".." / outside.name / "outside.json"),
                str(outside_path),
                "~/secret.json",
                "file:///etc/passwd",
            ):
                with self.assertRaises(ValueError, msg=f"Expected rejection for {bad_path}"):
                    self.runner.load_research_brief(
                        {"research_brief_path": bad_path},
                        allowed_base_dirs=[allowed],
                    )


class TestPromptContextAndNoInferInstruction(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_runner()
        cls.bundle = cls.runner.load_enterprise_bundle(force_reload=True)

    def test_state_context_maps_and_render_dynamic_prompt_for_all_gated_columns(self) -> None:
        brief = _sample_brief("PROMPT-WIRE-99")
        raw = json.dumps(brief).encode("utf-8")

        st = self.runner.init_pipeline_state(
            content_type="main_service_page",
            keyword="industrial heat pump engineering",
            location="United Kingdom",
            topic="commercial heat pump retrofits",
            desired_outcome="book a site survey",
            site_description="Chartered UK heat pump engineering firm.",
            initial_inputs={
                "research_brief_path": "gs://brief-bucket/thermaflow/brief.json",
                "brand_voice": "direct engineering practitioner",
                "first_party_evidence": [{"site": "Leeds Plant", "cop": 4.2}],
            },
            gcs_reader=lambda b, o: raw,
        )

        # init_pipeline_state eagerly resolved the gs:// brief
        self.assertEqual(st.get("research_brief", {}).get("marker"), "PROMPT-WIRE-99")

        ctx_by_id, ctx_by_name = self.runner._state_context_maps(st)
        self.assertIn("research_brief", ctx_by_name)
        self.assertIn("initial_inputs", ctx_by_name)
        self.assertEqual(ctx_by_name["research_brief"]["marker"], "PROMPT-WIRE-99")
        self.assertEqual(ctx_by_name["brand_voice"], "direct engineering practitioner")

        for fid in sorted(self.runner.RESEARCH_GATE_FIELD_IDS):
            fdef = self.bundle["fields_by_id"][fid]
            prompt = self.runner.render_dynamic_prompt(fdef, ctx_by_name, ctx_by_id)
            self.assertIn("PROMPT-WIRE-99", prompt, f"{fid} missing research_brief data")
            self.assertIn("INSUFFICIENT_DATA", prompt, f"{fid} missing INSUFFICIENT_DATA instruction")
            self.assertNotIn("infer", prompt.lower(), f"{fid} prompt must not instruct model to infer")


class TestExecutionLoopGateWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_runner()

    def test_run_pipeline_wires_gs_brief_and_enforces_both_gates(self) -> None:
        # 1) Partial gs:// brief lacking own.search_console + empty first_party_evidence
        partial_brief = _sample_brief("PARTIAL-GATED")
        partial_brief["own"]["search_console"] = None
        partial_brief["missing_data"] = ["no Search Console rows for this keyword"]
        partial_raw = json.dumps(partial_brief).encode("utf-8")
        partial_sha = hashlib.sha256(partial_raw).hexdigest()

        called_ids: list[str] = []
        prompts_seen: dict[str, str] = {}

        def _spy_llm(fdef: dict[str, Any], cfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
            fid = fdef["field_id"]
            called_ids.append(fid)
            prompts_seen[fid] = prompt
            return self.runner.synthesize_dry_run_value(fdef, st, prompt)

        res_blocked = self.runner.run_pipeline(
            content_type="main_service_page",
            keyword="industrial heat pump engineering",
            location="United Kingdom",
            start_stage=1,
            end_stage=4,
            dry_run=False,
            executor=_spy_llm,
            use_batching=False,
            use_adaptive_routing=False,
            max_workers=1,
            max_repair_attempts=0,
            strict_research_gate=True,
            enforce_evidence_gate=True,
            initial_inputs={
                "research_brief_path": "gs://brief-bucket/thermaflow/partial.json",
                "research_brief_sha256": partial_sha,
                "first_party_evidence": [],
            },
            gcs_reader=lambda b, o: partial_raw,
        )

        # L2-901 must be blocked before calling LLM and emit INSUFFICIENT_DATA
        self.assertNotIn("L2-901", called_ids)
        self.assertEqual(res_blocked["fields"]["L2-901"]["status"], "INSUFFICIENT_DATA")
        self.assertEqual(
            res_blocked["field_metadata"]["L2-901"]["execution_mode"],
            "research_brief_gate_blocked",
        )

        # L2-102 receives the gs:// brief in its prompt
        self.assertIn("L2-102", prompts_seen)
        self.assertIn("PARTIAL-GATED", prompts_seen["L2-102"])

        # L4-904 must be blocked before calling LLM and emit INSUFFICIENT_EVIDENCE
        self.assertNotIn("L4-904", called_ids)
        self.assertEqual(res_blocked["fields"]["L4-904"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(
            res_blocked["field_metadata"]["L4-904"]["execution_mode"],
            "evidence_gate_blocked",
        )

        # audit_research_and_evidence_gates detects both blocked outputs
        findings = self.runner.audit_research_and_evidence_gates(res_blocked["fields"])
        self.assertTrue(any("L2-901" in f for f in findings))
        self.assertTrue(any("L4-904" in f for f in findings))

        # 2) Complete gs:// brief + non-empty first_party_evidence -> all stages PASS
        complete_brief = _sample_brief("COMPLETE-GATED")
        complete_raw = json.dumps(complete_brief).encode("utf-8")
        complete_sha = hashlib.sha256(complete_raw).hexdigest()
        prompts_ok: dict[str, str] = {}

        def _spy_llm_ok(fdef: dict[str, Any], cfg: dict[str, Any], prompt: str, st: dict[str, Any]) -> Any:
            prompts_ok[fdef["field_id"]] = prompt
            return self.runner.synthesize_dry_run_value(fdef, st, prompt)

        res_ok = self.runner.run_pipeline(
            content_type="main_service_page",
            keyword="industrial heat pump engineering",
            location="United Kingdom",
            start_stage=1,
            end_stage=4,
            dry_run=False,
            executor=_spy_llm_ok,
            use_batching=False,
            use_adaptive_routing=False,
            max_workers=1,
            max_repair_attempts=0,
            strict_research_gate=True,
            enforce_evidence_gate=True,
            initial_inputs={
                "research_brief_path": "gs://brief-bucket/thermaflow/complete.json",
                "research_brief_sha256": complete_sha,
                "first_party_evidence": [{"site": "Birmingham Plant", "cop": 4.1}],
            },
            gcs_reader=lambda b, o: complete_raw,
        )
        self.assertEqual(res_ok["status"], "PASS")
        for fid in ("L2-101", "L2-102", "L2-901", "L2-902", "L3-901", "L3-902", "L4-910"):
            self.assertIn("COMPLETE-GATED", prompts_ok[fid])


class TestDirectAnthropicPayloadPreservation(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_runner()

    def setUp(self) -> None:
        self.runner.reset_direct_budget()

    def tearDown(self) -> None:
        self.runner.reset_direct_budget()

    def test_preserves_temperature_top_p_and_clamps_max_tokens(self) -> None:
        captured: list[dict[str, Any]] = []

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _fake_urlopen(req, timeout=None):
            captured.append(json.loads(req.data.decode("utf-8")))
            return _FakeResp(
                b'{"content":[{"type":"text","text":"OK"}],"usage":{"input_tokens":10,"output_tokens":5}}'
            )

        with mock.patch.dict(
            os.environ,
            {"ANTHROPIC_API_KEY": "sk-ant-unit", "WATERFALL_MAX_RUN_BUDGET_USD": "10.0"},
            clear=False,
        ), mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            # 1) Low max_tokens=32 is NOT inflated to >=8192; temperature=0.0 & top_p=0.85 preserved
            self.runner._invoke_proxy_model(
                "direct://in-project",
                None,
                {
                    "model": "claude-sonnet-5-6",
                    "temperature": 0.0,
                    "top_p": 0.85,
                    "max_tokens": 32,
                    "messages": [{"role": "user", "content": "Reply OK"}],
                },
                run_id="w6-run-1",
            )
            # 2) Claude 3 Haiku clamps max_tokens to 4096 and clamps temperature >1.0 to 1.0
            self.runner._invoke_proxy_model(
                "direct://in-project",
                None,
                {
                    "model": "claude-3-haiku-20240307",
                    "temperature": 1.4,
                    "max_tokens": 16384,
                    "messages": [{"role": "user", "content": "Short"}],
                },
                run_id="w6-run-2",
            )
            # 3) Claude 3.5 Sonnet clamps max_tokens to 8192; preserves top_p=0.92
            self.runner._invoke_proxy_model(
                "direct://in-project",
                None,
                {
                    "model": "claude-3-5-sonnet-20241022",
                    "top_p": 0.92,
                    "max_tokens": 32768,
                    "messages": [{"role": "user", "content": "Medium"}],
                },
                run_id="w6-run-3",
            )

        self.assertEqual(captured[0]["temperature"], 0.0)
        self.assertEqual(captured[0]["top_p"], 0.85)
        self.assertEqual(captured[0]["max_tokens"], 32)

        self.assertEqual(captured[1]["temperature"], 1.0)
        self.assertNotIn("top_p", captured[1])
        self.assertEqual(captured[1]["max_tokens"], 4096)

        self.assertNotIn("temperature", captured[2])
        self.assertEqual(captured[2]["top_p"], 0.92)
        self.assertEqual(captured[2]["max_tokens"], 8192)


if __name__ == "__main__":
    unittest.main()
