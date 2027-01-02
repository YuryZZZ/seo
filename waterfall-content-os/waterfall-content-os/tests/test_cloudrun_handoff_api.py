#!/usr/bin/env python3
"""Offline tests for read-only /v2/handoff/map, /v2/handoff/page, and /v2/handoff/bundle.zip in waterfall_v2_cloudrun_server.py."""

from __future__ import annotations

import copy
import gzip
import http.client
import io
import json
import os
import sys
import threading
import unittest
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
APP_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_search_silo_bridge as silo_bridge  # noqa: E402
import waterfall_v2_cloudrun_server as srv  # noqa: E402


class TestCloudRunHandoffApi(unittest.TestCase):
    """HTTP handler and dispatcher tests for /v2/handoff/map and /v2/handoff/page."""

    def setUp(self) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.WaterfallV2Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            headers: dict[str, str] = {}
            payload_bytes: bytes | None = None
            if body is not None:
                payload_bytes = json.dumps(body, allow_nan=False).encode("utf-8")
                headers["Content-Type"] = "application/json"
                headers["Content-Length"] = str(len(payload_bytes))
            conn.request(method, path, body=payload_bytes, headers=headers)
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw.strip() else {})
        finally:
            conn.close()

    def _request_bytes(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            conn.request(method, path, headers=dict(headers or {}))
            resp = conn.getresponse()
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, raw
        finally:
            conn.close()

    def test_handoff_map_full_and_priority_filter_preserves_counts(self) -> None:
        upstream_map = {
            "site": "costsandcontracts.co.uk",
            "counts": {"pages": 3, "high": 1, "medium": 1, "low": 1},
            "pages": [
                {"page_id": "jct-payment-notice", "priority": "high", "label": "JCT payment notice"},
                {"page_id": "final-account-dispute", "priority": "medium", "label": "Final account dispute"},
                {"page_id": "retention-release", "priority": "low", "label": "Retention release"},
            ],
            "handoff_problems": {},
        }
        expected_counts = copy.deepcopy(upstream_map["counts"])

        with mock.patch.object(silo_bridge, "fetch_handoff_map", return_value=upstream_map) as mocked_map:
            status_full, body_full = self._request_json("GET", "/v2/handoff/map?domain=costsandcontracts.co.uk")
            self.assertEqual(status_full, 200)
            self.assertEqual(body_full["site"], "costsandcontracts.co.uk")
            self.assertEqual(body_full["counts"], expected_counts)
            self.assertEqual(len(body_full["pages"]), 3)
            self.assertNotIn("filter_priority", body_full)
            mocked_map.assert_called_with("costsandcontracts.co.uk")

            status_high, body_high = self._request_json(
                "GET",
                "/v2/handoff/map?domain=https%3A%2F%2Fwww.costsandcontracts.co.uk%2Fservices&priority=high",
            )
            self.assertEqual(status_high, 200)
            self.assertEqual(body_high["counts"], expected_counts)
            self.assertEqual(upstream_map["counts"], expected_counts)
            self.assertEqual(len(upstream_map["pages"]), 3)
            self.assertEqual(body_high["filter_priority"], "high")
            self.assertEqual(body_high["filtered_count"], 1)
            self.assertEqual(
                body_high["pages"],
                [{"page_id": "jct-payment-notice", "priority": "high", "label": "JCT payment notice"}],
            )
            mocked_map.assert_called_with("www.costsandcontracts.co.uk")

    def test_handoff_map_validation_errors_and_non_get_405(self) -> None:
        bad_paths = [
            "/v2/handoff/map",
            "/v2/handoff/map?domain=",
            "/v2/handoff/map?domain=not_a_domain",
            "/v2/handoff/map?domain=../etc/passwd",
            "/v2/handoff/map?domain=ftp://example.com",
            "/v2/handoff/map?domain=http://[::1",
            "/v2/handoff/map?domain=costsandcontracts.co.uk&priority=urgent",
            "/v2/handoff/map?domain=costsandcontracts.co.uk&priority=",
        ]
        for path in bad_paths:
            with self.subTest(path=path):
                status, body = self._request_json("GET", path)
                self.assertEqual(status, 400, f"Expected 400 for {path}, got {status}: {body}")
                self.assertEqual(body.get("status"), "error")

        for method in ("POST", "DELETE"):
            status_405, body_405 = self._request_json(
                method,
                "/v2/handoff/map?domain=costsandcontracts.co.uk",
                body={} if method == "POST" else None,
            )
            self.assertEqual(status_405, 405)
            self.assertEqual(body_405.get("status"), "error")

        code_put, _ = srv.dispatch_request("PUT", "/v2/handoff/map?domain=costsandcontracts.co.uk", {})
        self.assertEqual(code_put, 405)

    def test_handoff_map_upstream_failure_returns_redacted_502(self) -> None:
        secret_token = "cloudrun-silo-secret-987654321"
        with mock.patch.dict(os.environ, {"SEARCH_SILO_API_TOKEN": secret_token}, clear=False):
            with mock.patch.object(
                silo_bridge,
                "fetch_handoff_map",
                side_effect=RuntimeError(
                    f"Search Silo handoff request failed (HTTP 500): "
                    f"auth failed for token={secret_token} Bearer {secret_token}"
                ),
            ):
                status, body = self._request_json(
                    "GET",
                    "/v2/handoff/map?domain=costsandcontracts.co.uk",
                )
        self.assertEqual(status, 502)
        self.assertEqual(body.get("status"), "error")
        dumped = json.dumps(body, allow_nan=False)
        self.assertNotIn(secret_token, dumped)
        self.assertIn("[REDACTED]", body.get("error", ""))

    def test_handoff_page_returns_verbatim_user_input_and_research_brief(self) -> None:
        upstream_page = {
            "_meta": {
                "label": "JCT payment notice",
                "created_at": "2027-01-01T17:11:38+00:00",
                "map_page": "jct-payment-notice",
                "priority": "high",
                "synthetic": False,
            },
            "user_input": {
                "raw_brief": (
                    "Site: UK construction contracts consultancy. Page type: main_service_page. "
                    "Main keyword: jct payment notice uk. Topics: Notice timelines; Pay less notices."
                ),
                "first_party_evidence": [],
                "site_url": "https://www.costsandcontracts.co.uk/jct-payment-notice",
            },
            "research_brief": {
                "keyword": "jct payment notice uk",
                "own_domain": "costsandcontracts.co.uk",
                "country": "gb",
                "generated_at": "2027-01-01T17:11:38+00:00",
                "data_completeness": {
                    "serp": True,
                    "competitor_pages": False,
                    "owned_metrics": False,
                    "ai_citations": False,
                },
                "serp": {"engines": {"brave": []}, "people_also_ask": [], "related_searches": []},
                "own": {"positions": {}, "ranking_url": None, "search_console": None, "ai_feature_clicks": None},
                "competitors": [],
                "benchmark": {"word_count": 0},
                "gaps": [{"issue": "not_ranking", "detail": "own site absent from top 10"}],
                "ai_citations": {},
                "missing_data": ["no competitor pages measured"],
            },
        }
        expected_user_input = copy.deepcopy(upstream_page["user_input"])
        expected_research_brief = copy.deepcopy(upstream_page["research_brief"])

        with mock.patch.object(silo_bridge, "fetch_handoff_page", return_value=upstream_page) as mocked_page:
            status, body = self._request_json(
                "GET",
                "/v2/handoff/page?domain=costsandcontracts.co.uk&page_id=jct-payment-notice",
            )
        self.assertEqual(status, 200)
        self.assertEqual(body["user_input"], expected_user_input)
        self.assertEqual(body["user_input"]["first_party_evidence"], [])
        self.assertEqual(body["research_brief"], expected_research_brief)
        mocked_page.assert_called_once_with("costsandcontracts.co.uk", "jct-payment-notice")

    def test_handoff_page_validation_errors_and_non_get_405(self) -> None:
        bad_queries = [
            {"domain": "costsandcontracts.co.uk"},
            {"domain": "costsandcontracts.co.uk", "page_id": ""},
            {"domain": "costsandcontracts.co.uk", "page_id": "../etc/passwd"},
            {"domain": "costsandcontracts.co.uk", "page_id": "a/b"},
            {"domain": "costsandcontracts.co.uk", "page_id": "a\\b"},
            {"domain": "costsandcontracts.co.uk", "page_id": "a..b"},
            {"domain": "costsandcontracts.co.uk", "page_id": "bad page"},
            {"domain": "costsandcontracts.co.uk", "page_id": "bad\x00id"},
            {"domain": "costsandcontracts.co.uk", "page_id": "x" * 121},
            {"domain": "", "page_id": "jct-payment-notice"},
            {"domain": "../evil", "page_id": "jct-payment-notice"},
        ]
        for params in bad_queries:
            qs = urllib.parse.urlencode(params)
            with self.subTest(params=params):
                status, body = self._request_json("GET", f"/v2/handoff/page?{qs}")
                self.assertEqual(status, 400, f"Expected 400 for {qs}, got {status}: {body}")
                self.assertEqual(body.get("status"), "error")

        for method in ("POST", "DELETE"):
            status_405, body_405 = self._request_json(
                method,
                "/v2/handoff/page?domain=costsandcontracts.co.uk&page_id=jct-payment-notice",
                body={} if method == "POST" else None,
            )
            self.assertEqual(status_405, 405)
            self.assertEqual(body_405.get("status"), "error")

    def test_handoff_page_upstream_404_and_redacted_502(self) -> None:
        secret_token = "cloudrun-page-secret-11223344"
        with mock.patch.dict(os.environ, {"SEARCH_SILO_API_TOKEN": secret_token}, clear=False):
            with mock.patch.object(
                silo_bridge,
                "fetch_handoff_page",
                side_effect=RuntimeError(
                    f"Search Silo handoff request failed (HTTP 404): Page not found (Bearer {secret_token})"
                ),
            ):
                status_404, body_404 = self._request_json(
                    "GET",
                    "/v2/handoff/page?domain=costsandcontracts.co.uk&page_id=missing-page",
                )
            self.assertEqual(status_404, 404)
            self.assertNotIn(secret_token, json.dumps(body_404, allow_nan=False))
            self.assertIn("[REDACTED]", body_404.get("error", ""))

            with mock.patch.object(
                silo_bridge,
                "fetch_handoff_page",
                side_effect=RuntimeError(f"Search Silo handoff request failed (HTTP 503): token={secret_token}"),
            ):
                status_502, body_502 = self._request_json(
                    "GET",
                    "/v2/handoff/page?domain=costsandcontracts.co.uk&page_id=jct-payment-notice",
                )
            self.assertEqual(status_502, 502)
            self.assertNotIn(secret_token, json.dumps(body_502, allow_nan=False))
            self.assertIn("[REDACTED]", body_502.get("error", ""))

    def test_handoff_gzipped_upstream_via_bridge_preserves_verbatim_payload(self) -> None:
        map_payload = {
            "site": "costsandcontracts.co.uk",
            "counts": {"pages": 1, "high": 1, "medium": 0, "low": 0},
            "pages": [{"page_id": "jct-payment-notice", "priority": "high", "label": "JCT payment notice"}],
        }
        page_payload = {
            "user_input": {"raw_brief": "Exact brief", "first_party_evidence": []},
            "research_brief": {"keyword": "jct payment notice uk", "gaps": []},
        }
        seen_auth: list[str | None] = []

        class _GzipSiloHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                seen_auth.append(self.headers.get("Authorization"))
                if self.path == "/silo/site/costsandcontracts.co.uk/handoff-map":
                    body = gzip.compress(json.dumps(map_payload, allow_nan=False).encode("utf-8"))
                elif self.path == "/silo/site/costsandcontracts.co.uk/handoff-pages/jct-payment-notice":
                    body = gzip.compress(json.dumps(page_payload, allow_nan=False).encode("utf-8"))
                else:
                    body = gzip.compress(json.dumps({"error": "not found"}, allow_nan=False).encode("utf-8"))
                    self.send_response(404)
                    self.send_header("Content-Encoding", "gzip")
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(200)
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), _GzipSiloHandler)
        upstream_port = upstream.server_address[1]
        t = threading.Thread(target=upstream.serve_forever, daemon=True)
        t.start()
        try:
            env = {
                "SEARCH_SILO_URL": f"http://127.0.0.1:{upstream_port}",
                "SEARCH_SILO_API_TOKEN": "gzip-test-token-42",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                st_m, body_m = self._request_json("GET", "/v2/handoff/map?domain=costsandcontracts.co.uk&priority=high")
                st_p, body_p = self._request_json(
                    "GET",
                    "/v2/handoff/page?domain=costsandcontracts.co.uk&page_id=jct-payment-notice",
                )
            self.assertEqual(st_m, 200)
            self.assertEqual(body_m["counts"], map_payload["counts"])
            self.assertEqual(body_m["filtered_count"], 1)
            self.assertEqual(st_p, 200)
            self.assertEqual(body_p["user_input"], page_payload["user_input"])
            self.assertEqual(body_p["user_input"]["first_party_evidence"], [])
            self.assertEqual(body_p["research_brief"], page_payload["research_brief"])
            self.assertEqual(seen_auth, ["Bearer gzip-test-token-42", "Bearer gzip-test-token-42"])
        finally:
            upstream.shutdown()
            upstream.server_close()
            t.join(timeout=5)

    def test_handoff_bundle_zip_download_headers_and_country(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("content_map.json", json.dumps({"site": "costsandcontracts.co.uk"}, allow_nan=False))
            zf.writestr(
                "page-jct-payment-notice.json",
                json.dumps({"user_input": {"first_party_evidence": []}}, allow_nan=False),
            )
        expected_zip_bytes = buf.getvalue()
        meta = {
            "own_domain": "costsandcontracts.co.uk",
            "zip_bytes": len(expected_zip_bytes),
            "files_count": 2,
            "has_content_map": True,
            "x_handoff_total_pages": 2,
            "x_handoff_problems_count": 0,
        }

        with mock.patch.object(
            silo_bridge,
            "fetch_handoff_bundle_zip",
            return_value=(expected_zip_bytes, meta),
        ) as mocked_zip:
            status, hdrs, raw = self._request_bytes(
                "GET",
                "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk",
            )
            self.assertEqual(status, 200)
            self.assertEqual(raw, expected_zip_bytes)
            with zipfile.ZipFile(io.BytesIO(raw), "r") as zf_out:
                self.assertEqual(zf_out.namelist(), ["content_map.json", "page-jct-payment-notice.json"])
            self.assertEqual(hdrs.get("content-type"), "application/zip")
            self.assertEqual(
                hdrs.get("content-disposition"),
                'attachment; filename="handoff-costsandcontracts.co.uk.zip"',
            )
            self.assertEqual(hdrs.get("cache-control"), "no-store")
            self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
            self.assertEqual(hdrs.get("x-handoff-total-pages"), "2")
            self.assertEqual(hdrs.get("x-handoff-problems-count"), "0")
            mocked_zip.assert_called_with("costsandcontracts.co.uk", country=None)

            status_gb, hdrs_gb, raw_gb = self._request_bytes(
                "GET",
                "/v2/handoff/bundle.zip?domain=https%3A%2F%2Fwww.costsandcontracts.co.uk%2Fservices&country=gb",
            )
            self.assertEqual(status_gb, 200)
            self.assertEqual(raw_gb, expected_zip_bytes)
            self.assertEqual(
                hdrs_gb.get("content-disposition"),
                'attachment; filename="handoff-www.costsandcontracts.co.uk.zip"',
            )
            mocked_zip.assert_called_with("www.costsandcontracts.co.uk", country="gb")

            status_upper, _hdrs_upper, _raw_upper = self._request_bytes(
                "GET",
                "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk&country=GB",
            )
            self.assertEqual(status_upper, 200)
            mocked_zip.assert_called_with("costsandcontracts.co.uk", country="gb")

    def test_handoff_bundle_zip_validation_errors_and_method_guard(self) -> None:
        bad_paths = [
            "/v2/handoff/bundle.zip",
            "/v2/handoff/bundle.zip?domain=",
            "/v2/handoff/bundle.zip?domain=not_a_domain",
            "/v2/handoff/bundle.zip?domain=../etc/passwd",
            "/v2/handoff/bundle.zip?domain=ftp://example.com",
            "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk&country=",
            "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk&country=u",
            "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk&country=usa",
            "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk&country=12",
            "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk&country=g1",
            "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk&country=../",
        ]
        for path in bad_paths:
            with self.subTest(path=path):
                status, body = self._request_json("GET", path)
                self.assertEqual(status, 400, f"Expected 400 for {path}, got {status}: {body}")
                self.assertEqual(body.get("status"), "error")

        for method in ("POST", "DELETE"):
            status_405, body_405 = self._request_json(
                method,
                "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk",
                body={} if method == "POST" else None,
            )
            self.assertEqual(status_405, 405)
            self.assertEqual(body_405.get("status"), "error")

        code_put, _ = srv.dispatch_request("PUT", "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk", {})
        self.assertEqual(code_put, 405)

    def test_handoff_bundle_zip_upstream_error_returns_redacted_502(self) -> None:
        secret_token = "cloudrun-bundle-secret-55667788"
        with mock.patch.dict(os.environ, {"SEARCH_SILO_API_TOKEN": secret_token}, clear=False):
            with mock.patch.object(
                silo_bridge,
                "fetch_handoff_bundle_zip",
                side_effect=RuntimeError(
                    f"Search Silo handoff bundle request failed (HTTP 503): "
                    f"token={secret_token} Bearer {secret_token}"
                ),
            ):
                status, body = self._request_json(
                    "GET",
                    "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk&country=gb",
                )
        self.assertEqual(status, 502)
        self.assertEqual(body.get("status"), "error")
        dumped = json.dumps(body, allow_nan=False)
        self.assertNotIn(secret_token, dumped)
        self.assertIn("[REDACTED]", body.get("error", ""))

        with mock.patch.object(
            silo_bridge,
            "fetch_handoff_bundle_zip",
            return_value="unexpected-non-tuple",  # type: ignore[arg-type]
        ):
            status_bad, body_bad = self._request_json(
                "GET",
                "/v2/handoff/bundle.zip?domain=costsandcontracts.co.uk",
            )
        self.assertEqual(status_bad, 502)
        self.assertEqual(body_bad.get("status"), "error")


if __name__ == "__main__":
    unittest.main()
