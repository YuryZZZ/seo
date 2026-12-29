"""Regression tests for Waterfall W2 (research brief handshake & gates) and W6 (Anthropic direct settings)."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"


def _load_runner() -> Any:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    path = SCRIPTS_DIR / "run_enterprise_waterfall_7stage.py"
    spec = importlib.util.spec_from_file_location("wf_brief_anthropic_runner", str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestWaterfallResearchBriefAndGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_runner()
        cls.bundle = cls.runner.load_enterprise_bundle(force_reload=True)

    def test_load_research_brief_gs_uri_with_stubbed_fetcher_and_sha256(self) -> None:
        brief_payload = {
            "schema_version": "4.8",
            "keyword": "industrial heat pumps",
            "serp": {"engines": {"google": [{"position": 1, "url": "https://example.org/p"}]}},
            "own": {"search_console": {"clicks": 42, "impressions": 1200}},
            "missing_data": [],
        }
        raw_bytes = json.dumps(brief_payload, sort_keys=True).encode("utf-8")
        digest = hashlib.sha256(raw_bytes).hexdigest()

        called_uris: list[str] = []

        def _fake_fetcher(gs_uri: str) -> bytes:
            called_uris.append(gs_uri)
            return raw_bytes

        loaded = self.runner.load_research_brief(
            {
                "research_brief_path": "gs://example-briefs/site/industrial-heat-pumps.json",
                "research_brief_sha256": digest,
            },
            gcs_fetcher=_fake_fetcher,
        )
        self.assertEqual(called_uris, ["gs://example-briefs/site/industrial-heat-pumps.json"])
        self.assertEqual(loaded, brief_payload)

        with self.assertRaises(ValueError):
            self.runner.load_research_brief(
                {
                    "research_brief_path": "gs://example-briefs/site/industrial-heat-pumps.json",
                    "research_brief_sha256": "0" * 64,
                },
                gcs_fetcher=_fake_fetcher,
            )

    def test_load_research_brief_gs_uri_uses_gcs_json_api_with_bearer_token(self) -> None:
        brief_payload = {"schema_version": "4.8", "keyword": "jct notice", "missing_data": []}
        raw_bytes = json.dumps(brief_payload).encode("utf-8")
        captured: dict[str, Any] = {}

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _fake_open(req, timeout=None):
            captured["url"] = req.full_url
            captured["auth"] = req.headers.get("Authorization")
            return _FakeResp(raw_bytes)

        with mock.patch.dict(os.environ, {"GCS_ACCESS_TOKEN": "ya29.fake-gcs-token"}, clear=False):
            with mock.patch.object(self.runner._GCS_NO_REDIRECT_OPENER, "open", side_effect=_fake_open):
                loaded = self.runner.load_research_brief(
                    {"research_brief_path": "gs://brief-bucket/example.co.uk/jct-notice.json"}
                )
        self.assertEqual(loaded, brief_payload)
        self.assertIn("https://storage.googleapis.com/storage/v1/b/brief-bucket/o/", captured["url"])
        self.assertEqual(captured["auth"], "Bearer ya29.fake-gcs-token")

    def test_load_research_brief_rejects_path_traversal_and_outside_allowed_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            allowed_file = Path(td1) / "brief.json"
            outside_file = Path(td2) / "secret.json"
            allowed_file.write_text(json.dumps({"keyword": "ok", "missing_data": []}), encoding="utf-8")
            outside_file.write_text(json.dumps({"secret": True}), encoding="utf-8")

            with mock.patch.dict(os.environ, {"WATERFALL_BRIEF_BASE_DIR": td1}, clear=False):
                ok = self.runner.load_research_brief({"research_brief_path": str(allowed_file)})
                self.assertEqual(ok, {"keyword": "ok", "missing_data": []})

                for bad_path in (
                    "../../etc/passwd",
                    "..\\..\\Windows\\win.ini",
                    "/etc/passwd",
                    "~/brief.json",
                    "file:///etc/passwd",
                    str(outside_file),
                ):
                    with self.assertRaises(ValueError, msg=f"Expected ValueError for {bad_path}"):
                        self.runner.load_research_brief({"research_brief_path": bad_path})

    def test_init_state_and_render_dynamic_prompt_l2_102_inject_research_brief(self) -> None:
        brief = {
            "schema_version": "4.8",
            "keyword": "zero trust edge gateway",
            "serp": {
                "engines": {
                    "google": [{"position": 1, "url": "https://rival.example/edge", "title": "Rival Edge"}]
                }
            },
            "competitors": [{"domain": "rival.example", "best_position": 1, "word_count": 2100}],
            "gaps": [{"topic": "bgp-anycast-failover-marker"}],
            "missing_data": [],
        }
        raw_bytes = json.dumps(brief).encode("utf-8")
        st = self.runner.init_pipeline_state(
            content_type="technical_deep_dive",
            keyword="zero trust edge gateway",
            location="United Kingdom",
            initial_inputs={"research_brief_path": "gs://briefs/site/zt.json"},
            gcs_fetcher=lambda _uri: raw_bytes,
        )
        self.assertEqual(st.get("research_brief"), brief)

        ctx_by_id, ctx_by_name = self.runner._state_context_maps(st)
        self.assertIn("research_brief", ctx_by_name)
        self.assertEqual(ctx_by_name["research_brief"], brief)

        l2_102 = self.bundle["fields_by_id"]["L2-102"]
        prompt = self.runner.render_dynamic_prompt(l2_102, ctx_by_name, ctx_by_id)
        self.assertIn("bgp-anycast-failover-marker", prompt)
        self.assertIn("rival.example", prompt)
        self.assertIn("INSUFFICIENT_DATA", prompt)
        self.assertNotIn("infer them from the brief", prompt.lower())
        self.assertNotIn("infer sensible specifics", prompt.lower())

    def test_real_execution_invokes_research_and_evidence_gates_before_accepting(self) -> None:
        brief_missing = {
            "schema_version": "4.8",
            "keyword": "jct payment notice",
            "own": {},
            "missing_data": ["own.search_console", "L2-102: competitor_pages not measured"],
        }
        model_calls: list[str] = []

        def _spy_executor(fdef: dict[str, Any], _cfg: dict[str, Any], _prompt: str, state: dict[str, Any]) -> Any:
            fid = fdef["field_id"]
            model_calls.append(fid)
            return self.runner.synthesize_dry_run_value(fdef, state, _prompt)

        # Stage 2 live execution with missing research brief inputs: L2-901 and L2-102 must be gated BEFORE model call
        st_l2 = self.runner.init_pipeline_state(
            content_type="main_service_page",
            keyword="jct payment notice",
            location="United Kingdom",
            initial_inputs={"research_brief": brief_missing},
        )
        res_l2 = self.runner.run_stage(
            2,
            st_l2,
            dry_run=False,
            executor=_spy_executor,
            use_batching=False,
            use_council_deliberation=False,
            max_workers=1,
            max_repair_attempts=0,
        )
        self.assertNotIn("L2-901", model_calls)
        self.assertNotIn("L2-102", model_calls)
        l2_901_out = res_l2["stage_fields"]["L2-901"]
        l2_102_out = res_l2["stage_fields"]["L2-102"]
        self.assertIn("INSUFFICIENT_DATA", json.dumps(l2_901_out))
        self.assertIn("INSUFFICIENT_DATA", json.dumps(l2_102_out))
        self.assertEqual(
            res_l2["state"]["field_metadata"]["L2-901"]["execution_mode"],
            "research_brief_gate_blocked",
        )

        # Stage 4 with empty first_party_evidence and enforce_evidence_gate=True: L4-904 must emit INSUFFICIENT_EVIDENCE
        model_calls.clear()
        st_l4 = self.runner.init_pipeline_state(
            content_type="main_service_page",
            keyword="jct payment notice",
            location="United Kingdom",
            initial_inputs={"first_party_evidence": []},
        )
        res_l4 = self.runner.run_stage(
            4,
            st_l4,
            dry_run=False,
            executor=_spy_executor,
            enforce_evidence_gate=True,
            use_batching=False,
            use_council_deliberation=False,
            max_workers=1,
            max_repair_attempts=0,
        )
        self.assertEqual(res_l4["stage_fields"]["L4-904"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(
            res_l4["state"]["field_metadata"]["L4-904"]["execution_mode"],
            "evidence_gate_blocked",
        )
        self.assertNotIn("L4-904", model_calls)


class TestAnthropicDirectGenerationSettings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_runner()

    def _invoke_anthropic_stub(self, payload: dict[str, Any]) -> dict[str, Any]:
        captured: dict[str, Any] = {}

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _fake_open(req, timeout=None):
            captured["url"] = req.full_url
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResp(b'{"content":[{"type":"text","text":"OK"}]}')

        self.runner.clear_depleted_models()
        self.runner.reset_direct_budget()
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-ant-test"}, clear=False):
            with mock.patch("urllib.request.urlopen", side_effect=_fake_open):
                out = self.runner._invoke_proxy_model(
                    "direct://in-project",
                    None,
                    payload,
                    max_retries=0,
                )
        self.assertEqual(out, "OK")
        return captured["body"]

    def test_direct_anthropic_preserves_temperature_top_p_and_small_max_tokens(self) -> None:
        body = self._invoke_anthropic_stub(
            {
                "model": "claude-sonnet-5-6",
                "temperature": 0.15,
                "top_p": 0.85,
                "max_tokens": 512,
                "messages": [
                    {"role": "system", "content": "Be strict."},
                    {"role": "user", "content": "Say OK."},
                ],
            }
        )
        self.assertEqual(body["model"], "claude-sonnet-5-6")
        self.assertEqual(body["temperature"], 0.15)
        self.assertEqual(body["top_p"], 0.85)
        self.assertEqual(body["max_tokens"], 512)
        self.assertEqual(body["system"], "Be strict.")

    def test_direct_anthropic_clamps_max_tokens_to_model_limit(self) -> None:
        body_haiku3 = self._invoke_anthropic_stub(
            {
                "model": "claude-3-haiku-20240307",
                "temperature": 0.0,
                "max_tokens": 16384,
                "messages": [{"role": "user", "content": "Say OK."}],
            }
        )
        self.assertEqual(body_haiku3["max_tokens"], 4096)

        body_sonnet35 = self._invoke_anthropic_stub(
            {
                "model": "claude-3-5-sonnet-20241022",
                "temperature": 0.2,
                "max_tokens": 32000,
                "messages": [{"role": "user", "content": "Say OK."}],
            }
        )
        self.assertEqual(body_sonnet35["max_tokens"], 8192)

        body_opus4 = self._invoke_anthropic_stub(
            {
                "model": "claude-opus-4-20250514",
                "temperature": 0.3,
                "max_tokens": 64000,
                "messages": [{"role": "user", "content": "Say OK."}],
            }
        )
        self.assertEqual(body_opus4["max_tokens"], 32000)


if __name__ == "__main__":
    unittest.main()
