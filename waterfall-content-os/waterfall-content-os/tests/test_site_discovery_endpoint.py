"""Unit and live loopback HTTP tests for POST /v2/site-discovery in run_local_waterfall_server."""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_local_waterfall_server import (  # noqa: E402
    create_local_server,
    handle_site_discovery_request,
)
import site_discovery  # noqa: E402


class TestSiteDiscoveryHandlerUnit(unittest.TestCase):
    def test_empty_and_whitespace_only_payloads_return_400(self) -> None:
        for payload in (None, {}, {"domain": "   ", "site_description": ""}, {"site_type": "  "}):
            code, resp = handle_site_discovery_request(payload)  # type: ignore[arg-type]
            self.assertEqual(code, 400, f"payload={payload!r} resp={resp!r}")
            self.assertEqual(resp["status"], "error")
            self.assertTrue(resp.get("error"))

    def test_invalid_urls_and_field_types_return_400(self) -> None:
        bad_payloads: list[dict[str, Any]] = [
            {"url": "http://[::1"},
            {"url": "javascript:alert(1)"},
            {"url": "file:///etc/passwd"},
            {"url": "https://user:pass@acme.io"},
            {"domain": "bad host with spaces"},
            {"domain": 123},
            {"domain": "acme.io", "site_type": "unknown_vertical"},
            {"domain": "acme.io", "site_type": 42},
            {"domain": "acme.io", "content_type": ["list"]},
            {"domain": "acme.io", "profile": "not-a-dict"},
            {"domain": "acme.io", "research_brief": ["not-a-dict"]},
            {"domain": "acme.io", "evidence_items": 999},
            {"domain": "acme.io", "required_categories": [123]},
            {"domain": "acme.io", "required_categories": {"bad": True}},
            {"domain": "acme.io", "max_prompt_chars": True},
            {"domain": "acme.io", "max_prompt_chars": 50},
            {"domain": "acme.io", "max_prompt_chars": 99999},
        ]
        for payload in bad_payloads:
            code, resp = handle_site_discovery_request(payload)
            self.assertEqual(code, 400, f"Expected 400 for {payload!r}, got {code}: {resp!r}")
            self.assertEqual(resp["status"], "error")

    def test_zero_gcp_zero_network_offline_determinism(self) -> None:
        secret_env = {
            "GOOGLE_APPLICATION_CREDENTIALS": "",
            "GCP_PROJECT": "",
            "OPENAI_API_KEY": "",
            "ANTHROPIC_API_KEY": "",
            "GEMINI_API_KEY": "",
            "LLM_PROXY_URL": "",
        }
        payload = {
            "url": "https://acme-cloud.io/platform",
            "site_type": "b2b_saas",
            "site_description": "Enterprise B2B SaaS workflow automation platform with REST API.",
            "first_party_evidence": [
                {
                    "type": "measurement",
                    "statement": "99.98% measured API uptime across 2026 Q1 telemetry",
                    "source": "internal-sla-report-2026",
                },
                {
                    "type": "credential",
                    "statement": "ISO 27001 certified security controls",
                    "source": "audit-cert-2026",
                },
            ],
            "required_categories": ["measurement", "credential"],
            "max_prompt_chars": 240,
        }
        with (
            mock.patch.dict(os.environ, secret_env, clear=False),
            mock.patch("urllib.request.urlopen", side_effect=AssertionError("Network call forbidden")),
        ):
            code1, resp1 = handle_site_discovery_request(payload)
            code2, resp2 = handle_site_discovery_request(payload)

        self.assertEqual(code1, 200)
        self.assertEqual(code2, 200)
        self.assertEqual(resp1, resp2)
        self.assertEqual(resp1["schema_version"], site_discovery.SCHEMA_VERSION)
        self.assertTrue(resp1["zero_gcp"])
        self.assertTrue(resp1["zero_network"])
        self.assertEqual(resp1["domain"], "acme-cloud.io")
        self.assertEqual(resp1["site_base_url"], "https://acme-cloud.io")
        self.assertEqual(resp1["site_type"], "b2b_saas")
        self.assertEqual(resp1["site_type_confidence"], 1.0)
        self.assertTrue(resp1["evidence_summary"]["is_sufficient_for_claims"])
        self.assertEqual(resp1["evidence_summary"]["canonical_count"], 2)
        self.assertLessEqual(len(resp1["prompt_block"]), 240)
        # Prompt block must remain metadata-only (no raw statement or source leakage)
        self.assertNotIn("99.98%", resp1["prompt_block"])
        self.assertNotIn("internal-sla-report-2026", resp1["prompt_block"])


class TestSiteDiscoveryHTTPEndpoint(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.httpd, cls.store, cls.server_mod = create_local_server(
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
        cls._thread.join(timeout=5)
        cls._tmp.cleanup()

    def _request_raw(
        self,
        method: str,
        path: str,
        raw_body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        req_headers = dict(headers or {})
        if raw_body is not None:
            req_headers.setdefault("Content-Type", "application/json")
        try:
            conn.request(method, path, body=raw_body, headers=req_headers)
            resp = conn.getresponse()
            body = resp.read()
            hdrs = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, hdrs, body
        finally:
            conn.close()

    def test_post_site_discovery_local_service_and_cors(self) -> None:
        payload = {
            "domain": "midlands-boilers.co.uk",
            "site_description": "Emergency boiler repair and Gas Safe heating engineers in Birmingham.",
            "location": "Birmingham, UK",
            "evidence_items": [
                {
                    "type": "certification",
                    "statement": "Gas Safe registered engineers (ID 543210)",
                    "source": "gassaferegister.co.uk",
                },
                "Verified customer reviews on Trustpilot praise rapid boiler repairs",
                {
                    "type": "certification",
                    "statement": "Gas Safe registered engineers (ID 543210)",
                    "source": "gassaferegister.co.uk",
                },
            ],
        }
        code, hdrs, raw = self._request_raw(
            "POST",
            "/v2/site-discovery",
            json.dumps(payload).encode("utf-8"),
            headers={"Origin": "http://localhost:3000"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(hdrs.get("access-control-allow-origin"), "http://localhost:3000")
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["schema_version"], "site_discovery_v1")
        self.assertEqual(body["runtime_mode"], "local")
        self.assertEqual(body["domain"], "midlands-boilers.co.uk")
        self.assertEqual(body["site_base_url"], "https://midlands-boilers.co.uk")
        self.assertEqual(body["site_type"], "local_service")
        self.assertGreater(body["site_type_confidence"], 0.0)
        # Duplicate evidence item must be deduplicated cleanly
        self.assertEqual(body["evidence_summary"]["raw_count"], 3)
        self.assertEqual(body["evidence_summary"]["canonical_count"], 2)
        self.assertIn("credential", body["evidence_summary"]["supplied_categories"])
        self.assertIn("testimonial", body["evidence_summary"]["supplied_categories"])
        self.assertTrue(body["plan"]["discovery_questions"])
        self.assertIn("Site Type: local_service", body["prompt_block"])
        self.assertNotIn("543210", body["prompt_block"])

    def test_post_site_discovery_with_nested_profile_and_research_brief(self) -> None:
        payload = {
            "profile": {
                "site_base_url": "https://editorial-hub.example.org",
                "topic": "Editorial guide and newsletter on data journalism",
            },
            "content_type": "informational_blog",
            "research_brief": {"keyword": "editorial guide", "gaps": ["author credentials"]},
        }
        code, hdrs, raw = self._request_raw(
            "POST",
            "/v2/site-discovery",
            json.dumps(payload).encode("utf-8"),
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(code, 200)
        self.assertIsNone(hdrs.get("access-control-allow-origin"))
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body["site_type"], "editorial_media")
        self.assertTrue(body["plan"]["detected_signals"]["research_brief"])
        self.assertEqual(body["domain"], "editorial-hub.example.org")

    def test_malformed_json_and_non_object_return_400(self) -> None:
        code1, _h1, raw1 = self._request_raw("POST", "/v2/site-discovery", b"{broken json")
        self.assertEqual(code1, 400)
        self.assertIn("Invalid JSON", json.loads(raw1.decode("utf-8")).get("error", ""))

        code2, _h2, raw2 = self._request_raw("POST", "/v2/site-discovery", b'["not", "an", "object"]')
        self.assertEqual(code2, 400)
        self.assertIn("JSON object", json.loads(raw2.decode("utf-8")).get("error", ""))

        code3, _h3, raw3 = self._request_raw("POST", "/v2/site-discovery", b"{}")
        self.assertEqual(code3, 400)
        self.assertEqual(json.loads(raw3.decode("utf-8"))["status"], "error")

    def test_get_method_returns_405(self) -> None:
        code, _hdrs, raw = self._request_raw("GET", "/v2/site-discovery")
        self.assertEqual(code, 405)
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body["status"], "error")
        self.assertIn("POST /v2/site-discovery", body["error"])


if __name__ == "__main__":
    unittest.main()
