"""Unit and live localhost HTTP tests for LocalStateStore and run_local_waterfall_server."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from local_state_store import (  # noqa: E402
    GenerationConflictError,
    LocalStateReadError,
    LocalStateStore,
)
from run_local_waterfall_server import create_local_server, wire_local_llm_router  # noqa: E402


class TestLocalStateStore(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = LocalStateStore(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_checkpoint_cas_lifecycle_and_conflict(self) -> None:
        data0, gen0 = self.store.load_checkpoint("waves/job1.json")
        self.assertIsNone(data0)
        self.assertEqual(gen0, 0)

        # Create with expected_generation=0
        res1 = self.store.save_checkpoint("waves/job1.json", {"stage": 1, "fields": {"L1-000": "ok"}}, expected_generation=0)
        self.assertEqual(res1["status"], "saved")
        self.assertEqual(res1["generation"], 1)

        data1, gen1 = self.store.load_checkpoint("waves/job1.json")
        self.assertEqual(gen1, 1)
        self.assertEqual(data1["stage"], 1)

        # Update with matching generation=1
        res2 = self.store.save_checkpoint("waves/job1.json", {"stage": 2, "fields": {"L1-000": "ok"}}, expected_generation=1)
        self.assertEqual(res2["generation"], 2)

        # Stale generation=1 must fail with GenerationConflictError and leave data intact
        with self.assertRaises(GenerationConflictError) as ctx:
            self.store.save_checkpoint("waves/job1.json", {"stage": 999}, expected_generation=1)
        self.assertEqual(ctx.exception.status_code, 412)
        self.assertEqual(ctx.exception.expected_generation, 1)
        self.assertEqual(ctx.exception.actual_generation, 2)

        data2, gen2 = self.store.load_checkpoint("waves/job1.json")
        self.assertEqual(gen2, 2)
        self.assertEqual(data2["stage"], 2)

    def test_gcs_compatible_upload_bytes_cas_412(self) -> None:
        raw1 = json.dumps({"v": 1}).encode("utf-8")
        up1 = self.store.upload_bytes(
            [("cas.json", raw1, "application/json")],
            bucket_name="bkt",
            prefix="waves",
            if_generation_match=0,
        )
        self.assertEqual(up1["status"], "uploaded")
        self.assertFalse(up1["precondition_failed"])
        self.assertEqual(up1["objects"][0]["generation"], 1)

        # Repeat with stale generation 0 -> 412 precondition_failed
        raw2 = json.dumps({"v": 2}).encode("utf-8")
        up2 = self.store.upload_bytes(
            [("cas.json", raw2, "application/json")],
            bucket_name="bkt",
            prefix="waves",
            if_generation_match=0,
        )
        self.assertEqual(up2["status"], "partial_failure")
        self.assertTrue(up2["precondition_failed"])
        self.assertEqual(up2["objects"][0]["http_status"], 412)

        # Retry with generation 1 -> succeeds at generation 2
        up3 = self.store.upload_bytes(
            [("cas.json", raw2, "application/json")],
            bucket_name="bkt",
            prefix="waves",
            if_generation_match=1,
        )
        self.assertEqual(up3["status"], "uploaded")
        self.assertEqual(up3["objects"][0]["generation"], 2)

    def test_concurrent_cas_updates_are_atomic_and_lossless(self) -> None:
        self.store.save_checkpoint("counter.json", {"count": 0}, expected_generation=0)
        threads = 8
        increments_per_thread = 5
        errors: list[Exception] = []

        def worker() -> None:
            try:
                for _ in range(increments_per_thread):
                    while True:
                        cur, gen = self.store.load_checkpoint("counter.json")
                        assert isinstance(cur, dict)
                        try:
                            self.store.save_checkpoint(
                                "counter.json",
                                {"count": int(cur["count"]) + 1},
                                expected_generation=gen,
                            )
                            break
                        except GenerationConflictError:
                            time.sleep(0.001)
                            continue
            except Exception as exc:
                errors.append(exc)

        pool = [threading.Thread(target=worker) for _ in range(threads)]
        for t in pool:
            t.start()
        for t in pool:
            t.join()

        self.assertEqual(errors, [])
        final_data, final_gen = self.store.load_checkpoint("counter.json")
        self.assertEqual(final_data["count"], threads * increments_per_thread)
        self.assertEqual(final_gen, 1 + threads * increments_per_thread)

    def test_corrupt_json_and_path_traversal_fail_closed(self) -> None:
        bad_path = self.store.objects_dir / "local-waterfall-assets" / "corrupt.json"
        bad_path.parent.mkdir(parents=True, exist_ok=True)
        bad_path.write_text("{not-valid-json", encoding="utf-8")
        with self.assertRaises(LocalStateReadError):
            self.store.load_checkpoint("corrupt.json")

        with self.assertRaises(ValueError):
            self.store.save_checkpoint("../escape.json", {"bad": True})

    def test_published_deliverables_and_artifact_listing(self) -> None:
        compiled = {
            "masterpiece_page_md": "# Industrial Battery Analytics\n\nBody text.",
            "masterpiece_page_ssr_html": "<!DOCTYPE html><html><body><h1>Industrial Battery Analytics</h1></body></html>",
            "media_and_voice_production_pack": {"assets": {}},
            "agentic_commerce_and_paid_pack": {"assets": {}},
            "summary": {"keyword": "industrial battery analytics", "slug": "industrial-battery-analytics"},
        }
        saved = self.store.save_published_deliverables("job-42", compiled)
        self.assertEqual(saved["status"], "saved")
        self.assertEqual(saved["job_id"], "job-42")
        self.assertEqual(saved["file_count"], 5)
        out_dir = Path(saved["output_dir"])
        self.assertTrue((out_dir / "masterpiece_page.md").is_file())
        self.assertTrue((out_dir / "masterpiece_page.html").is_file())
        self.assertTrue((out_dir / "deliverable_manifest.json").is_file())

        listing = self.store.list_artifacts()
        self.assertEqual(listing["status"], "ok")
        self.assertEqual(listing["source"], "local_state_store")
        self.assertGreaterEqual(listing["total_objects"], 5)
        self.assertTrue(any(a["name"].startswith("output/job-42/") for a in listing["artifacts"]))


class TestLocalWaterfallHTTPServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.httpd, cls.store, cls.server_mod = create_local_server(
            host="127.0.0.1",
            port=0,
            state_dir=cls._tmp.name,
            quiet=True,
        )
        cls.port = cls.httpd.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls._thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._thread.join(timeout=5)
        cls._tmp.cleanup()

    def _http_request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        url = f"{self.base_url}{path}"
        req_headers = dict(headers or {})
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()

    def test_health_and_cors(self) -> None:
        code, hdrs, raw = self._http_request(
            "GET",
            "/health",
            headers={"Origin": "http://localhost:3000"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(hdrs.get("access-control-allow-origin"), "http://localhost:3000")
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["runtime_mode"], "local")
        self.assertEqual(body["state_store"], "LocalStateStore")
        self.assertEqual(body["active_fields"], 60)

        opt_code, opt_hdrs, _ = self._http_request(
            "OPTIONS",
            "/v2/generate-masterpiece",
            headers={"Origin": "http://127.0.0.1:8088"},
        )
        self.assertEqual(opt_code, 204)
        self.assertEqual(opt_hdrs.get("access-control-allow-origin"), "http://127.0.0.1:8088")
        self.assertIn("POST", opt_hdrs.get("access-control-allow-methods", ""))

    def test_column_wiring_audit(self) -> None:
        code, _hdrs, raw = self._http_request("GET", "/v2/column-wiring-audit?include_columns=false")
        self.assertEqual(code, 200)
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["audit_passed"])
        self.assertEqual(body["total_active_columns"], 60)

    def test_system_readiness(self) -> None:
        code, _hdrs, raw = self._http_request("GET", "/v2/system-readiness")
        self.assertEqual(code, 200)
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["wiring_audit_passed"])
        self.assertEqual(body["readiness_band"], "PRODUCTION_READY")
        self.assertEqual(body["active_columns"], 60)

    def test_studio_endpoint_serves_html(self) -> None:
        code, hdrs, raw = self._http_request("GET", "/v2/studio")
        self.assertEqual(code, 200)
        self.assertIn("text/html", hdrs.get("content-type", ""))
        text = raw.decode("utf-8")
        self.assertIn("<!DOCTYPE html>", text)

    def test_generate_masterpiece_dry_run_and_local_artifacts(self) -> None:
        payload = {
            "job_id": "test-masterpiece-01",
            "content_type": "informational_blog",
            "keyword": "kubernetes finops cost allocation",
            "location": "Global",
            "site_base_url": "https://cloudops.example.io",
            "site_description": "Enterprise cloud engineering publication",
            "topic": "Kubernetes FinOps Cost Allocation",
            "desired_outcome": "Educate platform teams on chargeback governance",
            "dry_run": True,
            "defer_media": True,
            "include_pipeline_result": False,
        }
        code, _hdrs, raw = self._http_request("POST", "/v2/generate-masterpiece", payload)
        self.assertEqual(code, 200)
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body["status"], "ok")
        self.assertIn("deliverables", body)
        self.assertIn("masterpiece_page_md", body["deliverables"])
        self.assertIn("masterpiece_page_ssr_html", body["deliverables"])
        self.assertIn("local_output", body)
        self.assertEqual(body["local_output"]["job_id"], "test-masterpiece-01")
        self.assertTrue(Path(body["local_output"]["output_dir"]).is_dir())

        art_code, _art_hdrs, art_raw = self._http_request("GET", "/v2/published-artifacts")
        self.assertEqual(art_code, 200)
        art_body = json.loads(art_raw.decode("utf-8"))
        self.assertEqual(art_body["source"], "local_state_store")
        self.assertGreaterEqual(art_body["total_objects"], 5)

    def test_pre_publish_gate_with_local_approval_ledger(self) -> None:
        html_doc = (
            "<!DOCTYPE html><html lang='en'><head>"
            "<title>Zero-Trust API Gateway Guide</title>"
            "<meta name='description' content='Production architecture guide for zero-trust API gateways.'>"
            "<link rel='canonical' href='https://secops.example.io/zero-trust-api-gateway'>"
            "</head><body><h1>Zero-Trust API Gateway Guide</h1>"
            "<p>Zero-trust API gateways enforce mutual TLS and per-request authorization.</p>"
            "</body></html>"
        )
        md_doc = (
            "# Zero-Trust API Gateway Guide\n\n"
            "Zero-trust API gateways enforce mutual TLS and per-request authorization.\n"
        )
        approve_code, _hdrs, approve_raw = self._http_request(
            "POST",
            "/v2/approve-human-review",
            {
                "approved_by": "editor@secops.example.io",
                "target_ref": "zero-trust-api-gateway",
                "html_text": html_doc,
                "markdown_text": md_doc,
                "checklist_verified": True,
                "notes": "Verified locally via LocalStateStore",
            },
        )
        self.assertEqual(approve_code, 200)
        approve_body = json.loads(approve_raw.decode("utf-8"))
        self.assertEqual(approve_body["status"], "ok")
        self.assertTrue(approve_body["gcs_sync"]["uploaded"])
        self.assertEqual(approve_body["gcs_sync"]["source"], "local_state_store")

        gate_code, _ghdrs, gate_raw = self._http_request(
            "POST",
            "/v2/pre-publish-gate",
            {
                "html_text": html_doc,
                "markdown_text": md_doc,
                "primary_keyword": "zero-trust API gateway",
                "target_ref": "zero-trust-api-gateway",
                "human_review": approve_body["human_review"],
            },
        )
        self.assertEqual(gate_code, 200)
        gate_body = json.loads(gate_raw.decode("utf-8"))
        self.assertEqual(gate_body["status"], "ok")
        self.assertIn("gate", gate_body)
        self.assertIsInstance(gate_body["gate"], dict)

    def test_run_wave_persists_checkpoint_locally_without_gcp(self) -> None:
        ckpt_uri = "gs://local-wave-bkt/waves/row-local-1.json"
        c1, _h1, raw1 = self._http_request(
            "POST",
            "/v2/jobs/run-wave",
            {
                "stage_level": 1,
                "content_type": "technical_deep_dive",
                "keyword": "distributed consensus raft",
                "location": "Global",
                "checkpoint_uri": ckpt_uri,
                "dry_run": True,
            },
        )
        self.assertEqual(c1, 200)
        r1 = json.loads(raw1.decode("utf-8"))
        self.assertTrue(r1["checkpoint_saved"])
        self.assertGreater(r1["completed_columns"], 0)

        saved_ckpt, gen = self.store.load_checkpoint("waves/row-local-1.json", bucket="local-wave-bkt")
        self.assertIsInstance(saved_ckpt, dict)
        self.assertEqual(gen, 1)

        c2, _h2, raw2 = self._http_request(
            "POST",
            "/v2/jobs/run-wave",
            {
                "stage_level": 2,
                "content_type": "technical_deep_dive",
                "keyword": "distributed consensus raft",
                "location": "Global",
                "checkpoint_uri": ckpt_uri,
                "dry_run": True,
            },
        )
        self.assertEqual(c2, 200)
        r2 = json.loads(raw2.decode("utf-8"))
        self.assertTrue(r2["checkpoint_saved"])
        self.assertGreater(r2["completed_columns"], r1["completed_columns"])

        _saved_ckpt2, gen2 = self.store.load_checkpoint("waves/row-local-1.json", bucket="local-wave-bkt")
        self.assertEqual(gen2, 2)

    def test_local_providers_endpoint_read_only_and_redacted(self) -> None:
        code, _hdrs, raw = self._http_request("GET", "/v2/local-providers")
        self.assertEqual(code, 200)
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["read_only"])
        self.assertEqual(body["total_providers"], 10)
        provider_ids = {p["id"] for p in body["providers"]}
        self.assertEqual(
            provider_ids,
            {
                "stateless_llm_proxy",
                "openrouter",
                "openai",
                "anthropic",
                "deepseek",
                "gemini",
                "moonshot",
                "zai",
                "qwen",
                "ollama",
            },
        )
        for p in body["providers"]:
            self.assertNotIn("api_key", p)
            self.assertNotIn("token", p)
            self.assertIn(p["circuit_state"], ("closed", "open"))

        post_code, _phdrs, _praw = self._http_request("POST", "/v2/local-providers", {})
        self.assertEqual(post_code, 405)

    def test_local_config_endpoint_read_only_and_redacted(self) -> None:
        sentinel_secrets = {
            "OPENAI_API_KEY": "sk-proj-http-sentinel-secret-777777",
            "LANGFUSE_SECRET_KEY": "sk-lf-http-sentinel-secret-888888",
        }
        with mock.patch.dict(os.environ, sentinel_secrets, clear=False):
            code, _hdrs, raw = self._http_request("GET", "/v2/local-config")
        self.assertEqual(code, 200)
        raw_text = raw.decode("utf-8")
        for secret_val in sentinel_secrets.values():
            self.assertNotIn(secret_val, raw_text)
        body = json.loads(raw_text)
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["read_only"])
        self.assertTrue(body["redacted"])
        self.assertEqual(body["runtime_mode"], "local")
        self.assertEqual(body["state_store"], "LocalStateStore")
        self.assertIsInstance(body["live_routing_enabled"], bool)
        self.assertTrue(body["env"]["redacted"])
        self.assertIn("configured_secrets", body["env"])
        self.assertEqual(body["secrets"]["OPENAI_API_KEY"], {"set": True})
        self.assertEqual(body["secrets"]["LANGFUSE_SECRET_KEY"], {"set": True})
        self.assertIn("WATERFALL_LOCAL_STATE_DIR", body)
        self.assertIn("WATERFALL_LOCAL_PORT", body)
        self.assertEqual(body["providers"]["total_providers"], 10)

        post_code, _phdrs, _praw = self._http_request("POST", "/v2/local-config", {})
        self.assertEqual(post_code, 405)

    def test_local_graphs_routing_delegation_and_501_fallback(self) -> None:
        import run_local_waterfall_server as server_launcher

        # 1) Graceful 501 fallback when local_graph_endpoints.py is unavailable
        with mock.patch.object(server_launcher, "_try_load_local_graphs_module", return_value=None):
            c_get, _h1, raw_get = self._http_request("GET", "/v2/local-graphs")
            self.assertEqual(c_get, 501)
            b_get = json.loads(raw_get.decode("utf-8"))
            self.assertEqual(b_get["status"], "not_implemented")
            self.assertEqual(b_get["endpoint"], "/v2/local-graphs")

            c_post, _h2, raw_post = self._http_request(
                "POST",
                "/v2/local-graphs/run-article",
                {"keyword": "battery telemetry", "dry_run": True},
            )
            self.assertEqual(c_post, 501)
            b_post = json.loads(raw_post.decode("utf-8"))
            self.assertEqual(b_post["endpoint"], "/v2/local-graphs/run-article")

        # 2) Dynamic delegation when dispatch_local_graph_request is present
        seen_calls: list[tuple[str, str, Any]] = []

        def fake_dispatch(method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
            seen_calls.append((method, path, payload))
            return 200, {"status": "ok", "delegated_method": method, "delegated_path": path, "payload": payload}

        fake_mod = types.SimpleNamespace(dispatch_local_graph_request=fake_dispatch)
        with mock.patch.object(server_launcher, "_try_load_local_graphs_module", return_value=fake_mod):
            c_ok, _h3, raw_ok = self._http_request("GET", "/v2/local-graphs")
            self.assertEqual(c_ok, 200)
            b_ok = json.loads(raw_ok.decode("utf-8"))
            self.assertEqual(b_ok["delegated_method"], "GET")
            self.assertEqual(b_ok["delegated_path"], "/v2/local-graphs")

            c_run, _h4, raw_run = self._http_request(
                "POST",
                "/v2/local-graphs/run-council",
                {"field_id": "L1-000", "dry_run": True},
            )
            self.assertEqual(c_run, 200)
            b_run = json.loads(raw_run.decode("utf-8"))
            self.assertEqual(b_run["delegated_method"], "POST")
            self.assertEqual(b_run["payload"]["field_id"], "L1-000")
            self.assertEqual(len(seen_calls), 2)


class TestLocalLLMRouter(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        import local_llm_router as router_mod

        cls.router_mod = router_mod

    def test_provider_discovery_all_9_and_zero_secret_exposure(self) -> None:
        fake_env = {
            "STATELESS_LLM_PROXY_URL": "http://127.0.0.1:9001/v1",
            "STATELESS_LLM_PROXY_API_KEY": "sk-proxy-supersecret-111111",
            "OPENROUTER_API_KEY": "sk-or-v1-supersecret-222222",
            "OPENAI_API_KEY": "sk-proj-supersecret-333333",
            "ANTHROPIC_API_KEY": "sk-ant-supersecret-444444",
            "DEEPSEEK_API_KEY": "sk-deepseek-supersecret-555555",
            "GEMINI_API_KEY": "AIzaSySuperSecretGeminiKey666666",
            "MOONSHOT_API_KEY": "sk-moonshot-supersecret-999999",
            "ZAI_API_KEY": "zai-supersecret-token-777777",
            "QWEN_API_KEY": "sk-qwen-supersecret-888888",
            "OLLAMA_BASE_URL": "http://127.0.0.1:11434/v1",
        }
        router = self.router_mod.LocalLLMRouter(env=fake_env)
        status = router.get_provider_status()
        self.assertEqual(status["status"], "ok")
        self.assertTrue(status["read_only"])
        self.assertEqual(status["total_providers"], 10)
        self.assertEqual(status["configured_count"], 10)
        self.assertEqual(status["healthy_count"], 10)
        serialized = json.dumps(status)
        for secret in (
            "sk-proxy-supersecret-111111",
            "sk-or-v1-supersecret-222222",
            "sk-proj-supersecret-333333",
            "sk-ant-supersecret-444444",
            "sk-deepseek-supersecret-555555",
            "AIzaSySuperSecretGeminiKey666666",
            "sk-moonshot-supersecret-999999",
            "zai-supersecret-token-777777",
            "sk-qwen-supersecret-888888",
        ):
            self.assertNotIn(secret, serialized)

    def test_automatic_failover_and_secret_redaction(self) -> None:
        fake_env = {
            "OPENROUTER_API_KEY": "sk-or-v1-leaked-secret-999999",
            "DEEPSEEK_API_KEY": "sk-deepseek-backup-888888",
        }
        router = self.router_mod.LocalLLMRouter(env=fake_env, failure_threshold=1, cooldown_seconds=60.0)
        called: list[str] = []

        def fake_transport(spec: Any, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
            called.append(spec.id)
            if spec.id == "openrouter":
                raise RuntimeError("429 quota exceeded for Bearer sk-or-v1-leaked-secret-999999")
            return {"choices": [{"message": {"content": "Failover succeeded"}}], "usage": {"total_tokens": 12}}

        result = router.complete(
            [{"role": "user", "content": "Hello"}],
            transport=fake_transport,
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["provider"], "deepseek")
        self.assertEqual(result["content"], "Failover succeeded")
        self.assertEqual(called, ["openrouter", "deepseek"])
        dumped = json.dumps(result)
        self.assertNotIn("sk-or-v1-leaked-secret-999999", dumped)
        self.assertIn("[REDACTED]", dumped)
        self.assertTrue(router.is_circuit_open("openrouter"))

    def test_circuit_breaker_opens_and_recovers_after_cooldown(self) -> None:
        now = [1000.0]
        fake_env = {"OPENAI_API_KEY": "sk-proj-circuit-test-123456"}
        router = self.router_mod.LocalLLMRouter(
            env=fake_env,
            failure_threshold=2,
            cooldown_seconds=120.0,
            clock_fn=lambda: now[0],
        )
        self.assertFalse(router.is_circuit_open("openai"))
        router.record_failure("openai", "transient 502")
        self.assertFalse(router.is_circuit_open("openai"))
        router.record_failure("openai", "second 502")
        self.assertTrue(router.is_circuit_open("openai"))

        status_open = router.get_provider_status()
        openai_rec = next(p for p in status_open["providers"] if p["id"] == "openai")
        self.assertEqual(openai_rec["circuit_state"], "open")
        self.assertEqual(openai_rec["cooldown_remaining_seconds"], 120.0)
        self.assertFalse(openai_rec["available"])

        # Advance clock past cooldown -> auto-recovery
        now[0] += 121.0
        self.assertFalse(router.is_circuit_open("openai"))
        status_closed = router.get_provider_status()
        openai_rec2 = next(p for p in status_closed["providers"] if p["id"] == "openai")
        self.assertEqual(openai_rec2["circuit_state"], "closed")
        self.assertTrue(openai_rec2["available"])

    def test_anthropic_and_ollama_wire_formats(self) -> None:
        fake_env = {"ANTHROPIC_API_KEY": "sk-ant-test-wire-format-777777"}
        router = self.router_mod.LocalLLMRouter(env=fake_env)
        seen: list[tuple[str, str, dict[str, str], dict[str, Any]]] = []

        def fake_transport(spec: Any, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
            seen.append((spec.id, url, dict(headers), dict(payload)))
            if spec.wire_format == "anthropic":
                return {"content": [{"type": "text", "text": "Anthropic OK"}]}
            return {"choices": [{"message": {"content": "Ollama OK"}}]}

        r_ant = router.complete(
            [{"role": "system", "content": "Be concise."}, {"role": "user", "content": "Ping"}],
            provider="anthropic",
            transport=fake_transport,
        )
        self.assertEqual(r_ant["content"], "Anthropic OK")
        self.assertTrue(seen[0][1].endswith("/messages"))
        self.assertEqual(seen[0][3]["system"], "Be concise.")

        r_oll = router.complete(
            [{"role": "user", "content": "Local ping"}],
            provider="ollama",
            transport=fake_transport,
        )
        self.assertEqual(r_oll["provider"], "ollama")
        self.assertEqual(r_oll["content"], "Ollama OK")
        self.assertEqual(seen[1][1], "http://127.0.0.1:11434/v1/chat/completions")
        self.assertNotIn("Authorization", seen[1][2])


class TestLocalEnvLoader(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        import local_env_loader as env_mod
        import local_llm_router as router_mod

        cls.env_mod = env_mod
        cls.router_mod = router_mod

    def test_precedence_and_parsing_quotes_comments_exports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text(
                "\n".join(
                    [
                        "# base defaults",
                        "WATERFALL_LOCAL_PORT=8088",
                        'OLLAMA_MODEL="llama3.2" # inline comment',
                        "export DEEPSEEK_API_KEY='sk-from-dotenv-111111'",
                        "OPENAI_API_KEY=sk-from-dotenv-222222",
                    ]
                ),
                encoding="utf-8",
            )
            (root / ".env.local").write_text(
                "\n".join(
                    [
                        "WATERFALL_LOCAL_PORT=9090",
                        "DEEPSEEK_API_KEY=sk-from-dotenv-local-333333",
                    ]
                ),
                encoding="utf-8",
            )
            target_env = {"OPENAI_API_KEY": "sk-already-in-process-444444"}
            report = self.env_mod.load_local_env(root, target_env=target_env)
            self.assertEqual(report["status"], "ok")
            self.assertTrue(report["redacted"])
            self.assertEqual(len(report["loaded_files"]), 2)
            # Process env wins over both files
            self.assertEqual(target_env["OPENAI_API_KEY"], "sk-already-in-process-444444")
            # .env.local wins over .env
            self.assertEqual(target_env["WATERFALL_LOCAL_PORT"], "9090")
            self.assertEqual(target_env["DEEPSEEK_API_KEY"], "sk-from-dotenv-local-333333")
            # .env fills remaining
            self.assertEqual(target_env["OLLAMA_MODEL"], "llama3.2")

    def test_strict_secret_redaction_in_load_and_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env.local").write_text(
                "\n".join(
                    [
                        "STATELESS_LLM_PROXY_URL=http://user:pass@127.0.0.1:9001/v1?api_key=leak",
                        "OPENAI_API_KEY=sk-proj-supersecret-999999",
                        "LANGFUSE_SECRET_KEY=sk-lf-supersecret-888888",
                    ]
                ),
                encoding="utf-8",
            )
            target_env: dict[str, str] = {}
            report = self.env_mod.load_local_env(root, target_env=target_env)
            status = self.env_mod.get_redacted_env_status(
                target_env,
                loaded_files=report["loaded_files"],
            )
            dumped = json.dumps({"report": report, "status": status})
            for secret in ("sk-proj-supersecret-999999", "sk-lf-supersecret-888888", "user:pass", "api_key=leak"):
                self.assertNotIn(secret, dumped)
            self.assertTrue(status["configured_secrets"]["OPENAI_API_KEY"])
            self.assertTrue(status["configured_secrets"]["LANGFUSE_SECRET_KEY"])
            self.assertEqual(status["safe_settings"]["STATELESS_LLM_PROXY_URL"], "http://127.0.0.1:9001/v1")

    def test_load_local_env_files_multi_dir_and_override_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            d1, d2 = Path(tmp1), Path(tmp2)
            (d1 / ".env.local").write_text(
                'WATERFALL_LOCAL_PORT="9101" # primary\n',
                encoding="utf-8",
            )
            (d1 / ".env").write_text(
                "WATERFALL_LOCAL_PORT=9102\nOLLAMA_MODEL='mistral'\n",
                encoding="utf-8",
            )
            (d2 / ".env").write_text(
                "OLLAMA_MODEL=fallback-model\nWATERFALL_LOCAL_HOST=127.0.0.1\n",
                encoding="utf-8",
            )

            # Default override=False preserves existing shell env vars
            env_no_override = {"WATERFALL_LOCAL_PORT": "7777"}
            rep1 = self.env_mod.load_local_env_files(search_dirs=[d1, d2], target_env=env_no_override)
            self.assertEqual(rep1["status"], "ok")
            self.assertFalse(rep1["override"])
            self.assertEqual(len(rep1["loaded_files"]), 3)
            self.assertEqual(env_no_override["WATERFALL_LOCAL_PORT"], "7777")
            self.assertEqual(env_no_override["OLLAMA_MODEL"], "mistral")
            self.assertEqual(env_no_override["WATERFALL_LOCAL_HOST"], "127.0.0.1")

            # override=True overwrites existing env vars while .env.local still beats .env
            env_override = {"WATERFALL_LOCAL_PORT": "7777"}
            rep2 = self.env_mod.load_local_env_files(
                search_dirs=[d1, d2],
                override=True,
                target_env=env_override,
            )
            self.assertTrue(rep2["override"])
            self.assertEqual(env_override["WATERFALL_LOCAL_PORT"], "9101")
            self.assertEqual(env_override["OLLAMA_MODEL"], "mistral")

    def test_get_redacted_local_config_zero_secret_leak(self) -> None:
        fake_env = {
            "WATERFALL_LOCAL_PORT": "8099",
            "WATERFALL_LOCAL_STATE_DIR": "/tmp/custom-local-state",
            "OPENAI_API_KEY": "sk-proj-config-secret-111222",
            "DEEPSEEK_API_KEY": "sk-deepseek-config-secret-333444",
            "STATELESS_LLM_PROXY_URL": "http://admin:superpass@127.0.0.1:9001/v1?token=leak999",
        }
        cfg = self.env_mod.get_redacted_local_config(env=fake_env)
        dumped = json.dumps(cfg)
        for secret in (
            "sk-proj-config-secret-111222",
            "sk-deepseek-config-secret-333444",
            "admin:superpass",
            "token=leak999",
        ):
            self.assertNotIn(secret, dumped)
        self.assertTrue(cfg["redacted"])
        self.assertTrue(cfg["read_only"])
        self.assertEqual(cfg["WATERFALL_LOCAL_PORT"], "8099")
        self.assertEqual(cfg["WATERFALL_LOCAL_STATE_DIR"], "/tmp/custom-local-state")
        self.assertEqual(cfg["secrets"]["OPENAI_API_KEY"], {"set": True})
        self.assertEqual(cfg["secrets"]["DEEPSEEK_API_KEY"], {"set": True})
        self.assertEqual(cfg["secrets"]["ANTHROPIC_API_KEY"], {"set": False})
        self.assertEqual(cfg["providers"]["total_providers"], 10)
        self.assertGreaterEqual(cfg["providers"]["configured_count"], 2)

    def test_wire_local_llm_router_injects_executor_for_live_dry_run_false(self) -> None:
        captured_kwargs: list[dict[str, Any]] = []

        class _FakeStageRunner:
            def run_stage(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
                captured_kwargs.append(dict(kwargs))
                return {"status": "PASS", "executor_present": kwargs.get("executor") is not None}

            def run_pipeline(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
                captured_kwargs.append(dict(kwargs))
                return {"status": "PASS", "executor_present": kwargs.get("executor") is not None}

        class _FakeServerMod:
            STAGE_RUNNER = _FakeStageRunner()

        router = self.router_mod.LocalLLMRouter(env={"OLLAMA_BASE_URL": "http://127.0.0.1:11434/v1"})
        wire_local_llm_router(_FakeServerMod, router)

        # dry_run=True -> should NOT inject live executor
        r_dry = _FakeServerMod.STAGE_RUNNER.run_pipeline(dry_run=True)
        self.assertFalse(r_dry["executor_present"])

        # dry_run=False with configured Ollama -> MUST inject LocalLLMRouter executor
        r_live = _FakeServerMod.STAGE_RUNNER.run_stage(1, {}, dry_run=False)
        self.assertTrue(r_live["executor_present"])
        self.assertIs(getattr(captured_kwargs[-1]["executor"], "_local_llm_router", None), router)


if __name__ == "__main__":
    unittest.main()
