#!/usr/bin/env python3
"""Tests for TASK-148: GET /v2/local-traces, Studio UI artifacts & traces panels, and live E2E flow."""

from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import urllib.parse
from pathlib import Path
from typing import Any
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
APP_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_studio_ui  # noqa: E402
import run_local_waterfall_server as rls  # noqa: E402
from langfuse_client_v2 import LangfuseClientV2  # noqa: E402
from local_state_store import LocalStateStore  # noqa: E402


class TestLocalTracesEndpointUnit(unittest.TestCase):
    """Unit tests for GET /v2/local-traces dispatch, clamping, validation, and secret redaction."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="wf2_traces_unit_")
        self.store = LocalStateStore(self._tmp.name)
        self.dummy_server = types.SimpleNamespace(
            dispatch_request=lambda *a, **kw: (404, {"error": "not reached"})
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_missing_trace_file_returns_empty_list(self) -> None:
        with mock.patch.dict(os.environ, {"WATERFALL_LOCAL_TRACES_FILE": ""}, clear=False):
            code, resp = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local-traces",
            )
        self.assertEqual(code, 200)
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(resp["source"], "local_jsonl")
        self.assertFalse(resp["exists"])
        self.assertEqual(resp["count"], 0)
        self.assertEqual(resp["traces"], [])
        expected_default = (self.store.root_dir / "traces" / "langfuse_local_traces.jsonl").resolve()
        self.assertEqual(Path(resp["trace_path"]).resolve(), expected_default)

    def test_populated_jsonl_reloads_and_respects_limit_and_clamping(self) -> None:
        default_trace_path = self.store.root_dir / "traces" / "langfuse_local_traces.jsonl"
        client = LangfuseClientV2(dry_run=True, local_trace_path=default_trace_path)
        for idx in range(5):
            client.log_trace(
                f"trace-{idx}",
                f"run-{idx}",
                {"iteration": idx, "max_tokens": 2048},
                tags=["local"],
            )

        with mock.patch.dict(os.environ, {"WATERFALL_LOCAL_TRACES_FILE": ""}, clear=False):
            code_all, resp_all = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local-traces?limit=50",
            )
            self.assertEqual(code_all, 200)
            self.assertTrue(resp_all["exists"])
            self.assertEqual(resp_all["count"], 5)
            self.assertEqual(len(resp_all["traces"]), 5)
            # Non-secret token count metric must remain intact
            self.assertEqual(
                resp_all["traces"][-1]["payload"]["batch"][0]["body"]["metadata"]["max_tokens"],
                2048,
            )

            # Explicit limit=2 returns the 2 most recent events
            code_two, resp_two = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local-traces?limit=2",
            )
            self.assertEqual(code_two, 200)
            self.assertEqual(resp_two["count"], 2)
            ids = [ev["payload"]["batch"][0]["body"]["id"] for ev in resp_two["traces"]]
            self.assertEqual(ids, ["trace-3", "trace-4"])

            # Clamping below 1 -> 1, above 500 -> 500 (still returns all 5 available)
            code_low, resp_low = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local-traces?limit=0",
            )
            self.assertEqual(code_low, 200)
            self.assertEqual(resp_low["count"], 1)

            code_high, resp_high = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local-traces?limit=9999",
            )
            self.assertEqual(code_high, 200)
            self.assertEqual(resp_high["count"], 5)

    def test_env_override_path_is_honored(self) -> None:
        custom_path = Path(self._tmp.name) / "custom" / "override_traces.jsonl"
        client = LangfuseClientV2(dry_run=True, local_trace_path=custom_path)
        client.record_score("trace-env-1", "cohesion", 0.91, comment="ok")

        with mock.patch.dict(os.environ, {"WATERFALL_LOCAL_TRACES_FILE": str(custom_path)}, clear=False):
            code, resp = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local-traces",
            )
        self.assertEqual(code, 200)
        self.assertTrue(resp["exists"])
        self.assertEqual(Path(resp["trace_path"]).resolve(), custom_path.resolve())
        self.assertEqual(resp["count"], 1)
        self.assertEqual(resp["traces"][0]["payload"]["name"], "cohesion")

    def test_invalid_limit_returns_400_and_non_get_returns_405(self) -> None:
        for bad_path in (
            "/v2/local-traces?limit=abc",
            "/v2/local-traces?limit=3.14",
            "/v2/local-traces?limit=",
        ):
            with self.subTest(path=bad_path):
                code, resp = rls.dispatch_local_request(
                    self.dummy_server,
                    self.store,
                    "GET",
                    bad_path,
                )
                self.assertEqual(code, 400)
                self.assertEqual(resp["status"], "error")
                self.assertIn("limit", resp["error"].lower())

        code_post, resp_post = rls.dispatch_local_request(
            self.dummy_server,
            self.store,
            "POST",
            "/v2/local-traces",
            body={},
        )
        self.assertEqual(code_post, 405)
        self.assertEqual(resp_post["status"], "error")

    def test_secret_keys_are_recursively_redacted(self) -> None:
        trace_path = self.store.root_dir / "traces" / "langfuse_local_traces.jsonl"
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        sensitive_event = {
            "method": "POST",
            "path": "/api/public/ingestion",
            "timestamp": "2026-04-01T12:00:00.000Z",
            "mode": "buffered",
            "payload": {
                "batch": [
                    {
                        "type": "generation-create",
                        "body": {
                            "id": "obs-secret-test",
                            "name": "L2-101-research",
                            "metadata": {
                                "api_key": "sk-live-secret-api-key-111",
                                "OPENAI_API_KEY": "sk-openai-222",
                                "nested": {
                                    "client_secret": "super-secret-333",
                                    "access_token": "tok-444",
                                    "db_password": "pw-555",
                                    "Authorization": "Bearer bearer-666",
                                    "x-api-key": "hdr-key-777",
                                    "safe_note": "keep-this-visible",
                                    "total_tokens": 512,
                                },
                                "items": [
                                    {"token": "list-tok-888", "label": "ok"},
                                ],
                            },
                        },
                    }
                ]
            },
        }
        trace_path.write_text(json.dumps(sensitive_event) + "\n", encoding="utf-8")

        with mock.patch.dict(os.environ, {"WATERFALL_LOCAL_TRACES_FILE": ""}, clear=False):
            code, resp = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local-traces?limit=10",
            )
        self.assertEqual(code, 200)
        self.assertEqual(resp["count"], 1)

        serialized = json.dumps(resp)
        for leaked in (
            "sk-live-secret-api-key-111",
            "sk-openai-222",
            "super-secret-333",
            "tok-444",
            "pw-555",
            "bearer-666",
            "hdr-key-777",
            "list-tok-888",
        ):
            self.assertNotIn(leaked, serialized, f"Secret value leaked in /v2/local-traces: {leaked}")

        meta = resp["traces"][0]["payload"]["batch"][0]["body"]["metadata"]
        self.assertEqual(meta["api_key"], "[REDACTED]")
        self.assertEqual(meta["OPENAI_API_KEY"], "[REDACTED]")
        self.assertEqual(meta["nested"]["client_secret"], "[REDACTED]")
        self.assertEqual(meta["nested"]["access_token"], "[REDACTED]")
        self.assertEqual(meta["nested"]["db_password"], "[REDACTED]")
        self.assertEqual(meta["nested"]["Authorization"], "[REDACTED]")
        self.assertEqual(meta["nested"]["x-api-key"], "[REDACTED]")
        self.assertEqual(meta["items"][0]["token"], "[REDACTED]")
        # Benign fields preserved
        self.assertEqual(meta["nested"]["safe_note"], "keep-this-visible")
        self.assertEqual(meta["nested"]["total_tokens"], 512)
        self.assertEqual(meta["items"][0]["label"], "ok")


class TestStudioArtifactsAndTracesUI(unittest.TestCase):
    """Static HTML/JS verification for Published Artifacts & Offline Langfuse Traces Studio UI."""

    def setUp(self) -> None:
        self.html = local_studio_ui.render_studio_html()

    def test_studio_html_wires_artifacts_and_traces_endpoints_and_safe_dom(self) -> None:
        for expected in (
            "/v2/published-artifacts",
            "/v2/published-artifacts/file",
            "download=1",
            "encodeURIComponent",
            "/v2/local-traces?limit=50",
            "Published Artifacts",
            "Offline Langfuse Traces",
            "published_artifacts_body",
            "local_traces_body",
            "btn_refresh_local_traces",
            "local_traces_limit",
            "document.createElement",
            "textContent",
        ):
            self.assertIn(expected, self.html, f"Studio HTML missing expected token: {expected!r}")

        # Verify renderLibrary, renderPublishedArtifactsTable, and renderLocalTraces do not use innerHTML
        for fn_name in (
            "function renderPublishedArtifactsTable",
            "function renderLibrary",
            "function renderLocalTraces",
        ):
            start = self.html.find(fn_name)
            self.assertNotEqual(start, -1, f"Missing JS function {fn_name}")
            next_fn = self.html.find("\n  async function ", start + len(fn_name))
            next_sync = self.html.find("\n  function ", start + len(fn_name))
            candidates = [idx for idx in (next_fn, next_sync) if idx != -1]
            end = min(candidates) if candidates else len(self.html)
            fn_body = self.html[start:end]
            self.assertNotIn("innerHTML", fn_body, f"{fn_name} must use safe DOM construction, not innerHTML")

    def test_studio_inline_js_passes_node_syntax_check_if_available(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node is not installed in PATH")
        scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", self.html, flags=re.DOTALL | re.IGNORECASE)
        self.assertGreaterEqual(len(scripts), 1)
        with tempfile.TemporaryDirectory(prefix="wf2_js_check_") as tmpdir:
            js_file = Path(tmpdir) / "studio_inline.js"
            js_file.write_text("\n".join(scripts), encoding="utf-8")
            proc = subprocess.run(
                [node_bin, "--check", str(js_file)],
                capture_output=True,
                text=True,
                timeout=15,
            )
        self.assertEqual(
            proc.returncode,
            0,
            f"node --check failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )


class TestLiveLocalArtifactsAndTracesE2E(unittest.TestCase):
    """End-to-end live localhost HTTP test: generate masterpiece -> artifacts -> file serving -> traces + CORS."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="wf2_e2e_art_traces_")
        cls._env_patch = mock.patch.dict(os.environ, {"WATERFALL_LOCAL_TRACES_FILE": ""}, clear=False)
        cls._env_patch.start()
        cls.httpd, cls.store, cls.server_mod = rls.create_local_server(
            host="127.0.0.1",
            port=0,
            state_dir=cls._tmp.name,
            load_env=False,
            quiet=True,
        )
        cls.port = cls.httpd.server_address[1]
        cls._thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._thread.join(timeout=5.0)
        cls._env_patch.stop()
        cls._tmp.cleanup()

    def _raw_request(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        req_headers = dict(headers or {})
        payload_bytes: bytes | None = None
        if body is not None:
            payload_bytes = json.dumps(body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        try:
            conn.request(method, path, body=payload_bytes, headers=req_headers)
            resp = conn.getresponse()
            data = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, data
        finally:
            conn.close()

    def test_local_traces_cors_policy_over_http(self) -> None:
        for allowed in ("http://localhost:3000", "http://127.0.0.1:8088", "null"):
            st, hdrs, _ = self._raw_request("GET", "/v2/local-traces?limit=10", headers={"Origin": allowed})
            self.assertEqual(st, 200)
            self.assertEqual(hdrs.get("access-control-allow-origin"), allowed)
            self.assertEqual(hdrs.get("vary"), "Origin")

        st_bad, hdrs_bad, _ = self._raw_request(
            "GET",
            "/v2/local-traces?limit=10",
            headers={"Origin": "https://evil-attacker.example"},
        )
        self.assertEqual(st_bad, 200)
        self.assertNotIn("access-control-allow-origin", hdrs_bad)

        opt_bad, opt_hdrs, _ = self._raw_request(
            "OPTIONS",
            "/v2/local-traces",
            headers={"Origin": "https://evil-attacker.example"},
        )
        self.assertEqual(opt_bad, 403)
        self.assertNotIn("access-control-allow-origin", opt_hdrs)

        st_400, _hdrs_400, raw_400 = self._raw_request("GET", "/v2/local-traces?limit=notanint")
        self.assertEqual(st_400, 400)
        self.assertIn("limit", json.loads(raw_400.decode("utf-8"))["error"].lower())

    def test_e2e_generate_masterpiece_lists_serves_artifact_and_persists_traces(self) -> None:
        job_id = "e2e-studio-art-trace-01"
        st_gen, _hdrs_gen, raw_gen = self._raw_request(
            "POST",
            "/v2/generate-masterpiece",
            body={
                "job_id": job_id,
                "keyword": "distributed telemetry pipelines",
                "location": "Global",
                "site_base_url": "https://www.editorial-platform.org",
                "overall_site_description": "Independent distributed systems engineering journal",
                "page_topics_and_outcome": "Explain offline trace storage and artifact verification workflows",
                "content_type_profile": "technical_deep_dive",
                "content_type": "technical_deep_dive",
                "dry_run": True,
                "defer_media": True,
                "include_pipeline_result": False,
            },
        )
        self.assertEqual(st_gen, 200, raw_gen.decode("utf-8", errors="replace"))
        gen_data = json.loads(raw_gen.decode("utf-8"))
        self.assertEqual(gen_data["status"], "ok")
        self.assertIn("local_output", gen_data)
        self.assertEqual(gen_data["local_output"]["job_id"], job_id)

        # 1. GET /v2/published-artifacts lists the saved deliverable files
        st_list, _hdrs_list, raw_list = self._raw_request("GET", "/v2/published-artifacts")
        self.assertEqual(st_list, 200)
        list_data = json.loads(raw_list.decode("utf-8"))
        self.assertEqual(list_data["status"], "ok")
        artifact_names = [a["name"] for a in list_data.get("artifacts", [])]
        expected_html_artifact = f"output/{job_id}/masterpiece_page.html"
        expected_md_artifact = f"output/{job_id}/masterpiece_page.md"
        self.assertIn(expected_html_artifact, artifact_names)
        self.assertIn(expected_md_artifact, artifact_names)

        # 2. GET /v2/published-artifacts/file serves preview & download cleanly
        encoded_name = urllib.parse.quote(expected_html_artifact, safe="")
        st_prev, hdrs_prev, raw_prev = self._raw_request(
            "GET",
            f"/v2/published-artifacts/file?name={encoded_name}",
            headers={"Origin": "http://127.0.0.1:8088"},
        )
        self.assertEqual(st_prev, 200)
        self.assertEqual(hdrs_prev.get("content-type"), "text/html; charset=utf-8")
        self.assertEqual(hdrs_prev.get("x-content-type-options"), "nosniff")
        self.assertEqual(hdrs_prev.get("access-control-allow-origin"), "http://127.0.0.1:8088")
        self.assertNotIn("content-disposition", hdrs_prev)
        self.assertIn("<html", raw_prev.decode("utf-8", errors="replace").lower())

        st_dl, hdrs_dl, raw_dl = self._raw_request(
            "GET",
            f"/v2/published-artifacts/file?name={encoded_name}&download=1",
        )
        self.assertEqual(st_dl, 200)
        self.assertEqual(raw_dl, raw_prev)
        self.assertIn('attachment; filename="masterpiece_page.html"', hdrs_dl.get("content-disposition", ""))

        # 3. GET /v2/local-traces returns persisted dry-run Langfuse trace events
        st_tr, hdrs_tr, raw_tr = self._raw_request(
            "GET",
            "/v2/local-traces?limit=50",
            headers={"Origin": "http://localhost:8088"},
        )
        self.assertEqual(st_tr, 200)
        self.assertEqual(hdrs_tr.get("access-control-allow-origin"), "http://localhost:8088")
        tr_data = json.loads(raw_tr.decode("utf-8"))
        self.assertEqual(tr_data["status"], "ok")
        self.assertEqual(tr_data["source"], "local_jsonl")
        self.assertTrue(tr_data["exists"])
        self.assertGreater(tr_data["count"], 0)
        self.assertEqual(len(tr_data["traces"]), tr_data["count"])
        paths_seen = {ev.get("path") for ev in tr_data["traces"]}
        self.assertTrue(
            bool(paths_seen & {"/api/public/ingestion", "/api/public/scores"}),
            f"Expected Langfuse ingestion/score trace events, got paths={paths_seen!r}",
        )


if __name__ == "__main__":
    unittest.main()
