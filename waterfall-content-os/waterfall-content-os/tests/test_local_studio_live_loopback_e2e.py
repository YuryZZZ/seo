"""Live loopback E2E tests for Waterfall Local Studio & HTTP Server (TASK-177).

Boots `run_local_waterfall_server.py` on an ephemeral `127.0.0.1` port using
`ThreadingHTTPServer(("127.0.0.1", 0), ...)` with isolated temp storage,
zero GCP/cloud/paid API calls, and zero outbound network traffic.

Verifies end-to-end over real loopback HTTP:
1. `GET /v2/studio` -> 200 HTML containing `STUDIO_VERSION` badge and `#site_discovery_panel`.
2. `GET /v2/local-config` -> 200 JSON with `runtime_mode == "local"` and secret redaction.
3. `GET /v2/local-traces` (and `/v2/local/traces`) -> 200 JSON with redacted secrets.
4. `GET /v2/local-graphs` -> 200 JSON with `all_ready is True`.
5. `POST /v2/site-discovery` -> 200 deterministic JSON, 400 on malformed JSON/URL, 405 on GET.
6. `GET /v2/published-artifacts/file` -> 200 valid artifact with `nosniff` and 400 on `../` traversal.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_studio_ui  # noqa: E402
from run_local_waterfall_server import create_local_server  # noqa: E402

_CLOUD_AND_PAID_ENV_KEYS = (
    "GCP_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "VERTEX_PROJECT",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "WATERFALL_GCS_BUCKET",
    "K_SERVICE",
    "CLOUD_RUN_JOB",
    "DATABASE_URL",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "LLM_PROXY_URL",
    "STATELESS_LLM_PROXY_URL",
    "STATELESS_LLM_PROXY_API_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
)


class TestLocalStudioLiveLoopbackE2E(unittest.TestCase):
    """End-to-end live loopback HTTP suite for the local Waterfall v2 Studio & Server."""

    _tmp: tempfile.TemporaryDirectory[str]
    _env_patcher: Any
    _httpd: Any
    _store: Any
    _thread: threading.Thread
    port: int
    trace_file: Path
    outside_sentinel_path: Path
    outside_sentinel_value: str
    secret_sentinel: str

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="wf_loopback_e2e_")
        root = Path(cls._tmp.name)
        state_dir = root / "state"
        cls.trace_file = state_dir / "langfuse_traces.jsonl"
        cls.outside_sentinel_value = "OUTSIDE-SENTINEL-MUST-NOT-LEAK-TASK177"
        cls.outside_sentinel_path = root / "outside_secret.txt"
        cls.outside_sentinel_path.write_text(cls.outside_sentinel_value, encoding="utf-8")
        cls.secret_sentinel = "sk-live-secret-sentinel-task177-9999"

        clean_env = {k: v for k, v in os.environ.items() if k not in _CLOUD_AND_PAID_ENV_KEYS}
        clean_env["WATERFALL_LOCAL_TRACES_FILE"] = str(cls.trace_file)
        clean_env["WATERFALL_LOCAL_STATE_DIR"] = str(state_dir)
        clean_env["WATERFALL_OFFLINE_LOCAL"] = "1"
        cls._env_patcher = mock.patch.dict(os.environ, clean_env, clear=True)
        cls._env_patcher.start()

        cls._httpd, cls._store, _server_mod = create_local_server(
            host="127.0.0.1",
            port=0,
            state_dir=state_dir,
            load_env=False,
            quiet=True,
        )
        cls.port = int(cls._httpd.server_address[1])
        cls._thread = threading.Thread(target=cls._httpd.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        if getattr(cls, "_httpd", None) is not None:
            cls._httpd.shutdown()
            cls._httpd.server_close()
        if getattr(cls, "_thread", None) is not None:
            cls._thread.join(timeout=5.0)
        if getattr(cls, "_env_patcher", None) is not None:
            cls._env_patcher.stop()
        if getattr(cls, "_tmp", None) is not None:
            cls._tmp.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        req_headers = dict(headers or {})
        if body is not None:
            req_headers.setdefault("Content-Type", "application/json")
            req_headers["Content-Length"] = str(len(body))
        try:
            conn.request(method, path, body=body, headers=req_headers)
            resp = conn.getresponse()
            raw = resp.read()
            hdrs = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, hdrs, raw
        finally:
            conn.close()

    def test_01_studio_html_contains_version_badge_site_discovery_and_localhost_cors(self) -> None:
        status, headers, raw = self._request(
            "GET",
            "/v2/studio",
            headers={"Origin": "http://127.0.0.1:8080"},
        )
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("content-type", ""))
        self.assertEqual(headers.get("access-control-allow-origin"), "http://127.0.0.1:8080")

        html = raw.decode("utf-8")
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn('id="studio_version_badge"', html)
        self.assertIn(f"v{local_studio_ui.STUDIO_VERSION}", html)
        self.assertIn('id="site_discovery_panel"', html)
        self.assertIn("/v2/site-discovery", html)

        # Untrusted origin must not receive Access-Control-Allow-Origin
        status_evil, headers_evil, _ = self._request(
            "GET",
            "/v2/studio",
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(status_evil, 200)
        self.assertNotIn("access-control-allow-origin", headers_evil)

    def test_02_local_config_reports_local_runtime_mode_and_redacts_secrets(self) -> None:
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": self.secret_sentinel}, clear=False):
            status, headers, raw = self._request("GET", "/v2/local-config")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers.get("content-type", ""))
        raw_text = raw.decode("utf-8")
        self.assertNotIn(self.secret_sentinel, raw_text)
        data = json.loads(raw_text)
        self.assertEqual(data.get("runtime_mode"), "local")
        self.assertTrue(data.get("zero_gcp", True))

    def test_03_local_traces_endpoints_return_200_and_redact_secrets(self) -> None:
        self.trace_file.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "timestamp": "2026-12-30T15:15:00Z",
            "path": "/api/public/ingestion",
            "mode": "dry_run",
            "payload": {
                "api_key": self.secret_sentinel,
                "secret_key": "lf-sec-sentinel-task177",
                "authorization": "Bearer bearer-sentinel-task177",
                "access_token": "tok-sentinel-task177",
                "total_tokens": 1234,
                "batch": [
                    {
                        "type": "trace-create",
                        "body": {
                            "name": "loopback_e2e_trace",
                            "token": "nested-tok-sentinel-task177",
                        },
                    }
                ],
            },
        }
        self.trace_file.write_text(json.dumps(record) + "\n", encoding="utf-8")

        for endpoint, list_key in (
            ("/v2/local-traces?limit=20", "traces"),
            ("/v2/local/traces?limit=20", "events"),
        ):
            status, headers, raw = self._request("GET", endpoint)
            self.assertEqual(status, 200, f"{endpoint} -> {status}")
            self.assertIn("application/json", headers.get("content-type", ""))
            raw_text = raw.decode("utf-8")
            for leaked in (
                self.secret_sentinel,
                "lf-sec-sentinel-task177",
                "bearer-sentinel-task177",
                "tok-sentinel-task177",
                "nested-tok-sentinel-task177",
            ):
                self.assertNotIn(leaked, raw_text, f"{leaked} leaked via {endpoint}")

            data = json.loads(raw_text)
            self.assertEqual(data.get("status"), "ok")
            self.assertEqual(data.get("source"), "local_jsonl")
            self.assertTrue(data.get("exists"))
            items = data.get(list_key)
            self.assertIsInstance(items, list)
            self.assertGreaterEqual(len(items), 1)
            payload = items[-1]["payload"]
            self.assertEqual(payload.get("api_key"), "[REDACTED]")
            self.assertEqual(payload.get("secret_key"), "[REDACTED]")
            self.assertEqual(payload.get("authorization"), "[REDACTED]")
            self.assertEqual(payload.get("access_token"), "[REDACTED]")
            self.assertEqual(payload.get("total_tokens"), 1234)

    def test_04_local_graphs_returns_200_with_all_ready(self) -> None:
        status, headers, raw = self._request("GET", "/v2/local-graphs")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers.get("content-type", ""))
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data.get("status"), "ok")
        self.assertTrue(data.get("all_ready"), f"Expected all_ready=True, got: {data}")
        self.assertGreaterEqual(int(data.get("graph_count", 0)), 2)

    def test_05_site_discovery_200_deterministic_400_malformed_and_405_get(self) -> None:
        payload = {
            "url": "https://grid-controls.example.org/platform",
            "site_type": "b2b_saas",
            "site_description": "Grid Controls builds industrial SCADA telemetry software.",
            "first_party_evidence": [
                {
                    "type": "measurement",
                    "statement": "99.95% measured telemetry delivery across 2026 Q1",
                    "source": "internal-sla-2026",
                }
            ],
        }
        body = json.dumps(payload).encode("utf-8")

        s1, h1, r1 = self._request("POST", "/v2/site-discovery", body=body)
        s2, h2, r2 = self._request("POST", "/v2/site-discovery", body=body)
        self.assertEqual(s1, 200)
        self.assertEqual(s2, 200)
        self.assertIn("application/json", h1.get("content-type", ""))
        self.assertIn("application/json", h2.get("content-type", ""))

        d1 = json.loads(r1.decode("utf-8"))
        d2 = json.loads(r2.decode("utf-8"))
        self.assertEqual(d1, d2, "POST /v2/site-discovery must be deterministic")
        self.assertEqual(d1.get("status"), "ok")
        self.assertEqual(d1.get("schema_version"), "site_discovery_v1")
        self.assertEqual(d1.get("runtime_mode"), "local")
        self.assertTrue(d1.get("zero_gcp"))
        self.assertTrue(d1.get("zero_network"))
        self.assertIsInstance(d1.get("plan"), dict)
        self.assertTrue(d1["plan"].get("discovery_questions"))

        # 400 on malformed JSON, non-object JSON, empty object, and invalid URL
        for label, bad_body in (
            ("malformed_json", b"{not valid json"),
            ("non_object_json", b"[1, 2, 3]"),
            ("empty_object", b"{}"),
            ("invalid_ipv6_url", json.dumps({"url": "http://[::1"}).encode("utf-8")),
            ("javascript_url", json.dumps({"url": "javascript:alert(1)"}).encode("utf-8")),
        ):
            bad_status, _, bad_raw = self._request("POST", "/v2/site-discovery", body=bad_body)
            self.assertEqual(bad_status, 400, f"Expected 400 for {label}, got {bad_status}: {bad_raw!r}")
            bad_json = json.loads(bad_raw.decode("utf-8"))
            self.assertTrue(bad_json.get("error"), f"Missing error message for {label}")

        # 405 on GET
        get_status, _, get_raw = self._request("GET", "/v2/site-discovery")
        self.assertEqual(get_status, 405)
        get_json = json.loads(get_raw.decode("utf-8"))
        self.assertEqual(get_json.get("status"), "error")

    def test_06_published_artifact_file_serving_nosniff_and_traversal_rejection(self) -> None:
        job_id = "loopback-e2e-job-177"
        expected_html = "<!DOCTYPE html><html><head><title>E2E</title></head><body><h1>Loopback E2E</h1></body></html>"
        saved = self._store.save_published_deliverables(
            job_id,
            {
                "masterpiece_page_ssr_html": expected_html,
                "masterpiece_page_md": "# Loopback E2E\n\nVerified offline.\n",
            },
            summary={"job_id": job_id, "status": "PASS"},
        )
        self.assertTrue(saved.get("files"))

        # Valid preview
        art_name = f"output/{job_id}/masterpiece_page.html"
        status, headers, raw = self._request(
            "GET",
            f"/v2/published-artifacts/file?name={urllib.parse.quote(art_name, safe='')}",
        )
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("content-type", ""))
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(raw.decode("utf-8"), expected_html)

        # Valid attachment download
        manifest_name = f"output/{job_id}/deliverable_manifest.json"
        dl_status, dl_headers, dl_raw = self._request(
            "GET",
            f"/v2/published-artifacts/file?name={urllib.parse.quote(manifest_name, safe='')}&download=1",
        )
        self.assertEqual(dl_status, 200)
        self.assertEqual(dl_headers.get("x-content-type-options"), "nosniff")
        self.assertIn('attachment; filename="deliverable_manifest.json"', dl_headers.get("content-disposition", ""))
        dl_json = json.loads(dl_raw.decode("utf-8"))
        self.assertEqual(dl_json.get("job_id") or (dl_json.get("summary") or {}).get("job_id"), job_id)

        # Path traversal rejections (all must return 400 and never leak outside sentinel)
        for bad_name in (
            "../outside_secret.txt",
            "output/../outside_secret.txt",
            f"output/{job_id}/../../outside_secret.txt",
            f"output/{job_id}/../../../outside_secret.txt",
            "..%2Foutside_secret.txt",
        ):
            t_status, _, t_raw = self._request(
                "GET",
                f"/v2/published-artifacts/file?name={bad_name}",
            )
            self.assertEqual(t_status, 400, f"Expected 400 for traversal {bad_name!r}, got {t_status}")
            self.assertNotIn(self.outside_sentinel_value, t_raw.decode("utf-8", errors="replace"))


if __name__ == "__main__":
    unittest.main()
