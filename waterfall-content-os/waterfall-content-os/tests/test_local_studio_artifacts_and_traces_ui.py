#!/usr/bin/env python3
"""Unit & localhost HTTP tests for TASK-148: GET /v2/local/traces, Studio UI safe DOM hooks, and L5-908 patcher alignment."""

from __future__ import annotations

import http.client
import importlib.util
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
from pathlib import Path
from typing import Any
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
APP_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = APP_ROOT / "scripts"
REPO_ROOT = APP_ROOT.parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_studio_ui  # noqa: E402
import run_local_waterfall_server as rls  # noqa: E402
from langfuse_client_v2 import LangfuseClientV2  # noqa: E402
from local_state_store import LocalStateStore  # noqa: E402


def _load_patcher_module() -> Any:
    patcher_path = SCRIPTS_DIR / "patch_and_validate_waterfall_v4_8_17_spec.py"
    spec = importlib.util.spec_from_file_location("task148_spec_patcher_ui", str(patcher_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestLocalTracesSlashEndpoint(unittest.TestCase):
    """Tests for read-only GET /v2/local/traces dispatch, limit validation, secret redaction, and HTTP serving."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="wf2_local_traces_slash_")
        self.store = LocalStateStore(self._tmp.name)
        self.dummy_server = types.SimpleNamespace(
            dispatch_request=lambda *a, **kw: (404, {"error": "not reached"})
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_empty_default_trace_file_returns_empty_events(self) -> None:
        with mock.patch.dict(os.environ, {"WATERFALL_LOCAL_TRACES_FILE": ""}, clear=False):
            code, resp = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local/traces",
            )
        self.assertEqual(code, 200)
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(resp["source"], "local_jsonl")
        self.assertEqual(resp["total_returned"], 0)
        self.assertEqual(resp["events"], [])
        self.assertFalse(resp["exists"])
        expected_path = self.store.root_dir / "traces" / "langfuse_traces.jsonl"
        self.assertEqual(Path(resp["trace_file"]).resolve(), expected_path.resolve())

    def test_populated_jsonl_and_limit_window_and_env_override(self) -> None:
        default_file = self.store.root_dir / "traces" / "langfuse_traces.jsonl"
        client = LangfuseClientV2(dry_run=True, local_trace_path=default_file)
        for i in range(6):
            client.log_trace(
                f"trace-slash-{i}",
                f"pipeline-run-{i}",
                {"keyword": f"topic-{i}", "max_tokens": 4096},
                tags=["local", "task-148"],
            )

        with mock.patch.dict(os.environ, {"WATERFALL_LOCAL_TRACES_FILE": ""}, clear=False):
            code_def, resp_def = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local/traces",
            )
            self.assertEqual(code_def, 200)
            self.assertEqual(resp_def["status"], "ok")
            self.assertEqual(resp_def["source"], "local_jsonl")
            self.assertTrue(resp_def["exists"])
            self.assertEqual(resp_def["total_returned"], 6)
            self.assertEqual(len(resp_def["events"]), 6)

            code_lim, resp_lim = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local/traces?limit=2",
            )
            self.assertEqual(code_lim, 200)
            self.assertEqual(resp_lim["total_returned"], 2)
            ids = [ev["payload"]["batch"][0]["body"]["id"] for ev in resp_lim["events"]]
            self.assertEqual(ids, ["trace-slash-4", "trace-slash-5"])

            # Boundary limits 1 and 200 are accepted
            code_min, resp_min = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local/traces?limit=1",
            )
            self.assertEqual(code_min, 200)
            self.assertEqual(resp_min["total_returned"], 1)

            code_max, resp_max = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local/traces?limit=200",
            )
            self.assertEqual(code_max, 200)
            self.assertEqual(resp_max["total_returned"], 6)

        # WATERFALL_LOCAL_TRACES_FILE override takes precedence
        override_file = Path(self._tmp.name) / "env_override" / "custom_traces.jsonl"
        env_client = LangfuseClientV2(dry_run=True, local_trace_path=override_file)
        env_client.record_score("trace-env-override", "ssr_parity", 0.98, comment="verified")

        with mock.patch.dict(os.environ, {"WATERFALL_LOCAL_TRACES_FILE": str(override_file)}, clear=False):
            code_env, resp_env = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local/traces?limit=50",
            )
        self.assertEqual(code_env, 200)
        self.assertEqual(Path(resp_env["trace_file"]).resolve(), override_file.resolve())
        self.assertEqual(resp_env["total_returned"], 1)
        self.assertEqual(resp_env["events"][0]["payload"]["name"], "ssr_parity")

    def test_invalid_limit_returns_400_and_non_get_returns_405(self) -> None:
        invalid_paths = (
            "/v2/local/traces?limit=abc",
            "/v2/local/traces?limit=3.5",
            "/v2/local/traces?limit=",
            "/v2/local/traces?limit=0",
            "/v2/local/traces?limit=-10",
            "/v2/local/traces?limit=201",
            "/v2/local/traces?limit=9999",
        )
        for bad_path in invalid_paths:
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
            "/v2/local/traces",
            body={},
        )
        self.assertEqual(code_post, 405)
        self.assertEqual(resp_post["status"], "error")

    def test_zero_secret_leakage_in_trace_events(self) -> None:
        trace_file = self.store.root_dir / "traces" / "langfuse_traces.jsonl"
        trace_file.parent.mkdir(parents=True, exist_ok=True)
        env_secret = "env-super-secret-value-99887766"
        event = {
            "method": "POST",
            "path": "/api/public/ingestion",
            "timestamp": "2026-12-30T11:30:00.000Z",
            "mode": "buffered",
            "payload": {
                "batch": [
                    {
                        "type": "generation-create",
                        "body": {
                            "id": "obs-redact-1",
                            "name": "L3-010-draft",
                            "metadata": {
                                "keyword": "distributed telemetry",
                                "max_tokens": 2048,
                                "api_key": "sk-proj-secret-field-11111111",
                                "OPENAI_API_KEY": "sk-proj-openai-field-22222222",
                                "client_secret": "client-secret-33333333",
                                "authorization": "Bearer bearer-secret-44444444",
                                "db_password": "db-password-55555555",
                                "error_msg": (
                                    f"Upstream failed with Bearer inline-tok-66666666 "
                                    f"and key AIzaSyInlineGemini77777777 and {env_secret}"
                                ),
                                "safe_note": "keep-visible",
                            },
                        },
                    }
                ]
            },
        }
        trace_file.write_text(json.dumps(event) + "\n", encoding="utf-8")

        with mock.patch.dict(
            os.environ,
            {
                "WATERFALL_LOCAL_TRACES_FILE": "",
                "LANGFUSE_SECRET_KEY": env_secret,
            },
            clear=False,
        ):
            code, resp = rls.dispatch_local_request(
                self.dummy_server,
                self.store,
                "GET",
                "/v2/local/traces?limit=50",
            )
        self.assertEqual(code, 200)
        self.assertEqual(resp["total_returned"], 1)
        dumped = json.dumps(resp)
        for leaked in (
            "sk-proj-secret-field-11111111",
            "sk-proj-openai-field-22222222",
            "client-secret-33333333",
            "bearer-secret-44444444",
            "db-password-55555555",
            "inline-tok-66666666",
            "AIzaSyInlineGemini77777777",
            env_secret,
        ):
            self.assertNotIn(leaked, dumped, f"Secret leaked in /v2/local/traces response: {leaked}")

        meta = resp["events"][0]["payload"]["batch"][0]["body"]["metadata"]
        self.assertEqual(meta["api_key"], "[REDACTED]")
        self.assertEqual(meta["OPENAI_API_KEY"], "[REDACTED]")
        self.assertEqual(meta["client_secret"], "[REDACTED]")
        self.assertEqual(meta["authorization"], "[REDACTED]")
        self.assertEqual(meta["db_password"], "[REDACTED]")
        self.assertIn("[REDACTED]", meta["error_msg"])
        # Non-secret keys must remain preserved
        self.assertEqual(meta["keyword"], "distributed telemetry")
        self.assertEqual(meta["max_tokens"], 2048)
        self.assertEqual(meta["safe_note"], "keep-visible")

    def test_live_http_get_local_traces_and_cors(self) -> None:
        trace_file = self.store.root_dir / "traces" / "langfuse_traces.jsonl"
        client = LangfuseClientV2(dry_run=True, local_trace_path=trace_file)
        client.log_trace("trace-http-1", "http-test", {"keyword": "local observability"})

        with mock.patch.dict(os.environ, {"WATERFALL_LOCAL_TRACES_FILE": ""}, clear=False):
            httpd, _store, _mod = rls.create_local_server(
                host="127.0.0.1",
                port=0,
                state_dir=self._tmp.name,
                load_env=False,
                quiet=True,
            )
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                try:
                    conn.request(
                        "GET",
                        "/v2/local/traces?limit=10",
                        headers={"Origin": "http://127.0.0.1:8088"},
                    )
                    resp = conn.getresponse()
                    raw = resp.read()
                    hdrs = {k.lower(): v for k, v in resp.getheaders()}
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(hdrs.get("access-control-allow-origin"), "http://127.0.0.1:8088")
                    body = json.loads(raw.decode("utf-8"))
                    self.assertEqual(body["status"], "ok")
                    self.assertEqual(body["source"], "local_jsonl")
                    self.assertEqual(body["total_returned"], 1)

                    conn.request("GET", "/v2/local/traces?limit=bad")
                    resp_400 = conn.getresponse()
                    raw_400 = resp_400.read()
                    self.assertEqual(resp_400.status, 400)
                    self.assertEqual(json.loads(raw_400.decode("utf-8"))["status"], "error")

                    conn.request(
                        "OPTIONS",
                        "/v2/local/traces",
                        headers={"Origin": "https://untrusted.example"},
                    )
                    resp_403 = conn.getresponse()
                    resp_403.read()
                    self.assertEqual(resp_403.status, 403)
                finally:
                    conn.close()
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=5.0)


class TestLocalStudioArtifactsAndTracesUI(unittest.TestCase):
    """Tests for local_studio_ui.render_studio_html() artifacts & traces UI hooks and safe DOM rendering."""

    def setUp(self) -> None:
        self.html = local_studio_ui.render_studio_html()

    def test_studio_html_contains_artifacts_and_local_traces_hooks_and_safe_dom(self) -> None:
        for expected in (
            "/v2/published-artifacts",
            "/v2/published-artifacts/file",
            "download=1",
            "/v2/local/traces",
            "/v2/local/traces?limit=50",
            "Published Artifacts",
            "Local Traces",
            "document.createElement",
            "textContent",
            "encodeURIComponent",
        ):
            self.assertIn(expected, self.html, f"Missing expected Studio UI hook: {expected!r}")

        # Verify artifact & trace renderers never inject untrusted content via innerHTML
        for fn_name in (
            "function renderPublishedArtifactsTable",
            "function renderLibrary",
            "function renderLocalTraces",
        ):
            start = self.html.find(fn_name)
            self.assertNotEqual(start, -1, f"Missing JS renderer: {fn_name}")
            next_async = self.html.find("\n  async function ", start + len(fn_name))
            next_sync = self.html.find("\n  function ", start + len(fn_name))
            bounds = [i for i in (next_async, next_sync) if i != -1]
            end = min(bounds) if bounds else len(self.html)
            body = self.html[start:end]
            self.assertNotIn("innerHTML", body, f"{fn_name} must never use innerHTML")

    def test_studio_inline_js_valid_syntax_with_node_check(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node is not installed in PATH")
        scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", self.html, flags=re.DOTALL | re.IGNORECASE)
        self.assertGreaterEqual(len(scripts), 1)
        with tempfile.TemporaryDirectory(prefix="wf2_studio_js_") as tmpdir:
            js_path = Path(tmpdir) / "studio.js"
            js_path.write_text("\n".join(scripts), encoding="utf-8")
            proc = subprocess.run(
                [node_bin, "--check", str(js_path)],
                capture_output=True,
                text=True,
                timeout=15,
            )
        self.assertEqual(
            proc.returncode,
            0,
            f"node --check failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )


class TestPatcherL5908ContractAlignment(unittest.TestCase):
    """Verify _column_contract_patches()['L5-908'] matches L5.json without unread L4-901.value."""

    def test_l5_908_rules_override_drops_unread_l4_901_and_matches_l5_contract(self) -> None:
        patch_mod = _load_patcher_module()
        l5_patch = patch_mod._column_contract_patches()["L5-908"]
        rules = l5_patch["rules_override"]

        self.assertGreaterEqual(len(rules), 2)
        for rule in rules:
            self.assertNotIn("L4-901.value", rule)
        self.assertIn("L5-907.items", rules[1])

        l5_contract_path = REPO_ROOT / "waterfall-contracts" / "contracts" / "L5.json"
        l5_doc = json.loads(l5_contract_path.read_text(encoding="utf-8"))
        l5_908 = next(c for c in l5_doc["columns"] if c["field_id"] == "L5-908")
        self.assertEqual(rules, l5_908["system_instruction"]["rules"])


if __name__ == "__main__":
    unittest.main()
