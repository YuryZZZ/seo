#!/usr/bin/env python3
"""Tests for gzip handling, handoff endpoints, token redaction, and Cloud validator CLI."""

from __future__ import annotations

import contextlib
import copy
import gzip
import io
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
BRIDGE_SCRIPTS_DIR = APP_ROOT / "scripts"
ROOT_SCRIPTS_DIR = REPO_ROOT / "scripts"

for _p in (str(BRIDGE_SCRIPTS_DIR), str(ROOT_SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import local_search_silo_bridge as bridge  # noqa: E402
import validate_cloud_search_silo as validator  # noqa: E402


def _make_stub_server(routes: dict[str, dict[str, Any]]) -> tuple[ThreadingHTTPServer, list[dict[str, Any]]]:
    recorded_requests: list[dict[str, Any]] = []

    class StubHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            recorded_requests.append(
                {
                    "path": self.path,
                    "accept_encoding": self.headers.get("Accept-Encoding", ""),
                    "x_silo_token": self.headers.get("X-Silo-Token", ""),
                    "authorization": self.headers.get("Authorization", ""),
                }
            )
            spec = routes.get(self.path)
            if spec is None:
                body = json.dumps({"error": f"not found: {self.path}"}).encode("utf-8")
                self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            status = int(spec.get("status", 200))
            payload = spec.get("body")
            if isinstance(payload, bytes):
                raw_bytes = payload
            elif isinstance(payload, str):
                raw_bytes = payload.encode("utf-8")
            else:
                raw_bytes = json.dumps(payload).encode("utf-8")

            use_gzip = bool(spec.get("gzip", False))
            if use_gzip:
                raw_bytes = gzip.compress(raw_bytes)

            self.send_response(status)
            self.send_header("Content-Type", spec.get("content_type", "application/json"))
            if use_gzip:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(raw_bytes)))
            self.end_headers()
            self.wfile.write(raw_bytes)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
    return httpd, recorded_requests


class TestLocalSearchSiloBridgeHandoff(unittest.TestCase):
    def test_silo_headers_advertise_gzip(self) -> None:
        headers = bridge._silo_headers("tok-header-test-1234")
        self.assertEqual(headers.get("Accept"), "application/json")
        self.assertEqual(headers.get("Accept-Encoding"), "gzip")
        self.assertEqual(headers.get("X-Silo-Token"), "tok-header-test-1234")
        self.assertEqual(headers.get("Authorization"), "Bearer tok-header-test-1234")

    def test_gzip_and_plain_json_responses_decoded_transparently(self) -> None:
        large_pack = {
            "site_domain": "example.co.uk",
            "content_briefs": [{"keyword": f"kw-{i}", "notes": "x" * 200} for i in range(50)],
        }
        plain_map = {
            "site": "example.co.uk",
            "counts": {"pages": 1},
            "pages": [{"page_id": "jct-adjudication", "priority": "high"}],
            "handoff_problems": {},
        }
        routes = {
            "/silo/site/example.co.uk/content-pack": {"status": 200, "body": large_pack, "gzip": True},
            "/silo/site/example.co.uk/handoff-map": {"status": 200, "body": plain_map, "gzip": False},
        }
        httpd, reqs = _make_stub_server(routes)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
            st, pack_res = bridge.fetch_silo_content_pack(
                "https://example.co.uk/services",
                base_url=base_url,
                silo_token="tok-gzip-test",
            )
            self.assertEqual(st, 200)
            self.assertEqual(pack_res["content_pack"], large_pack)

            hmap = bridge.fetch_handoff_map(
                "example.co.uk",
                silo_url=base_url,
                silo_token="tok-gzip-test",
            )
            self.assertEqual(hmap, plain_map)
            self.assertTrue(all("gzip" in r["accept_encoding"].lower() for r in reqs))
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)

    def test_fetch_handoff_map_and_page_preserve_payload_and_empty_evidence(self) -> None:
        handoff_map_payload = {
            "site": "costsandcontracts.co.uk",
            "counts": {"pages": 2, "high": 1, "medium": 1, "low": 0},
            "pages": [
                {"page_id": "jct-payment-notice", "priority": "high", "label": "JCT payment notice"},
                {"page_id": "final-account-dispute", "priority": "medium", "label": "Final account dispute"},
            ],
            "handoff_problems": {},
        }
        handoff_page_payload = {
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
                    "Main keyword: jct payment notice uk. Topics: Notice timelines; Pay less notices. "
                    "Target outcome: book consultation. Market: United Kingdom, en."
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
        expected_user_input = copy.deepcopy(handoff_page_payload["user_input"])
        expected_research_brief = copy.deepcopy(handoff_page_payload["research_brief"])

        routes = {
            "/silo/site/costsandcontracts.co.uk/handoff-map": {
                "status": 200,
                "body": handoff_map_payload,
                "gzip": True,
            },
            "/silo/site/costsandcontracts.co.uk/handoff-pages/jct-payment-notice": {
                "status": 200,
                "body": handoff_page_payload,
                "gzip": True,
            },
        }
        httpd, _reqs = _make_stub_server(routes)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
            got_map = bridge.fetch_handoff_map("costsandcontracts.co.uk", silo_url=base_url, timeout=15)
            self.assertEqual(got_map, handoff_map_payload)

            got_page = bridge.fetch_handoff_page(
                "costsandcontracts.co.uk",
                "jct-payment-notice",
                silo_url=base_url,
                timeout=15,
            )
            self.assertEqual(got_page["user_input"], expected_user_input)
            self.assertEqual(got_page["research_brief"], expected_research_brief)
            self.assertEqual(got_page["user_input"]["first_party_evidence"], [])
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)

    def test_http_errors_redact_search_silo_api_token(self) -> None:
        secret_token = "silo-secret-token-987654321"
        routes = {
            "/silo/site/example.co.uk/handoff-map": {
                "status": 500,
                "body": {
                    "error": f"Upstream auth failed with token {secret_token} and Bearer {secret_token}",
                },
                "gzip": True,
            },
            "/silo/site/example.co.uk/handoff-pages/page-1": {
                "status": 401,
                "body": f"Unauthorized for token={secret_token}",
                "content_type": "text/plain",
                "gzip": False,
            },
        }
        httpd, _reqs = _make_stub_server(routes)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
            with mock.patch.dict(os.environ, {"SEARCH_SILO_API_TOKEN": secret_token}, clear=False):
                st_500, err_500 = bridge._http_get_json(
                    f"{base_url}/silo/site/example.co.uk/handoff-map",
                    silo_token=secret_token,
                )
                self.assertEqual(st_500, 500)
                self.assertNotIn(secret_token, json.dumps(err_500))
                self.assertIn("[REDACTED]", err_500["error"])

                with self.assertRaises(RuntimeError) as ctx_map:
                    bridge.fetch_handoff_map("example.co.uk", silo_url=base_url, silo_token=secret_token)
                self.assertNotIn(secret_token, str(ctx_map.exception))
                self.assertIn("[REDACTED]", str(ctx_map.exception))

                st_401, err_401 = bridge._http_get_json(
                    f"{base_url}/silo/site/example.co.uk/handoff-pages/page-1",
                    silo_token=secret_token,
                )
                self.assertEqual(st_401, 401)
                self.assertNotIn(secret_token, json.dumps(err_401))

                with self.assertRaises(RuntimeError) as ctx_page:
                    bridge.fetch_handoff_page(
                        "example.co.uk",
                        "page-1",
                        silo_url=base_url,
                        silo_token=secret_token,
                    )
                self.assertNotIn(secret_token, str(ctx_page.exception))
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)

    def test_validate_cloud_search_silo_cli_parsing_backward_compatible(self) -> None:
        defaults = validator.parse_args([])
        self.assertEqual(defaults.base_url, validator.DEFAULT_URL)
        self.assertEqual(defaults.project, validator.DEFAULT_PROJECT)
        self.assertEqual(defaults.domain, validator.DEFAULT_DOMAIN)
        self.assertFalse(defaults.check_handoff)

        pos_only = validator.parse_args(["https://custom.run.app/", "proj-a", "site.co.uk"])
        self.assertEqual(pos_only.base_url, "https://custom.run.app/")
        self.assertEqual(pos_only.project, "proj-a")
        self.assertEqual(pos_only.domain, "site.co.uk")
        self.assertFalse(pos_only.check_handoff)

        pos_with_flag = validator.parse_args(
            ["https://custom.run.app", "proj-b", "site-b.co.uk", "--check-handoff"]
        )
        self.assertEqual(pos_with_flag.base_url, "https://custom.run.app")
        self.assertEqual(pos_with_flag.project, "proj-b")
        self.assertEqual(pos_with_flag.domain, "site-b.co.uk")
        self.assertTrue(pos_with_flag.check_handoff)

        flag_only = validator.parse_args(["--check-handoff"])
        self.assertEqual(flag_only.base_url, validator.DEFAULT_URL)
        self.assertEqual(flag_only.project, validator.DEFAULT_PROJECT)
        self.assertEqual(flag_only.domain, validator.DEFAULT_DOMAIN)
        self.assertTrue(flag_only.check_handoff)

    def test_validate_cloud_search_silo_check_handoff_end_to_end(self) -> None:
        domain = "costsandcontracts.co.uk"
        secret_token = "cloud-secret-token-never-print-42"
        handoff_pages = [{"page_id": f"page-{i}", "priority": "high"} for i in range(281)]
        routes = {
            "/health": {"status": 200, "body": {"status": "ok"}},
            f"/silo/site/{domain}/content-pack": {
                "status": 200,
                "gzip": True,
                "body": {
                    "content_briefs": [{"keyword": f"k-{i}"} for i in range(281)],
                    "leaderboard": [{"domain": f"comp-{i}.co.uk"} for i in range(1522)],
                    "silo_map": {"summary": {"total_keywords_mapped": 25000}},
                    "ai_citation_report": {"engines": {"google_ai_search": {"queries": 120}}},
                },
            },
            f"/silo/site/{domain}/developments": {
                "status": 200,
                "body": {"summary": {"total_pages": 281}},
            },
            f"/audit?url={validator.urllib.parse.quote('https://www.gov.uk/')}&own_domain={domain}": {
                "status": 200,
                "body": {
                    "url": "https://www.gov.uk/",
                    "status": "ok",
                    "status_code": 200,
                    "word_count": 808,
                },
            },
            f"/serp?q=jct+payment+notice+uk&engines=brave&own_domain={domain}": {
                "status": 200,
                "body": {"results": []},
            },
            f"/silo/runs?own_domain={domain}&limit=500": {
                "status": 200,
                "body": {
                    "runs": [
                        {
                            "id": 1,
                            "steps": ["cloud_seed_ingest", "page_audit", "serp"],
                            "status": "ok",
                            "started_at": "2027-01-01T00:00:00Z",
                        }
                    ]
                },
            },
            f"/silo/site/{domain}/handoff-map": {
                "status": 200,
                "gzip": True,
                "body": {
                    "site": domain,
                    "pages": handoff_pages,
                    "handoff_problems": {},
                },
            },
            f"/silo/site/{domain}/handoff-pages/page-0": {
                "status": 200,
                "gzip": True,
                "body": {
                    "_meta": {"map_page": "page-0", "priority": "high", "synthetic": False},
                    "user_input": {
                        "raw_brief": "Site: Costs & Contracts. Main keyword: jct adjudication uk.",
                        "first_party_evidence": [],
                    },
                    "research_brief": {"keyword": "jct adjudication uk"},
                },
            },
        }
        httpd, _reqs = _make_stub_server(routes)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
            buf_out = io.StringIO()
            buf_err = io.StringIO()
            with (
                mock.patch.object(validator, "_fetch_api_token", return_value=secret_token),
                contextlib.redirect_stdout(buf_out),
                contextlib.redirect_stderr(buf_err),
            ):
                rc = validator.main([base_url, "redbuilt-websites", domain, "--check-handoff"])
            self.assertEqual(rc, 0)
            stdout_text = buf_out.getvalue()
            stderr_text = buf_err.getvalue()
            self.assertNotIn(secret_token, stdout_text)
            self.assertNotIn(secret_token, stderr_text)
            report = json.loads(stdout_text)
            live_db = report["live_db_recording_test"]
            self.assertEqual(live_db["live_audit_url"], "https://www.gov.uk/")
            self.assertEqual(live_db["live_audit_status"], "ok")
            self.assertEqual(live_db["live_audit_status_code"], 200)
            self.assertEqual(live_db["live_audit_word_count"], 808)
            self.assertIn("handoff_validation", report)
            hv = report["handoff_validation"]
            self.assertEqual(hv["pages_count"], 281)
            self.assertEqual(hv["handoff_problems_count"], 0)
            self.assertEqual(hv["first_page_id"], "page-0")
            self.assertTrue(hv["first_party_evidence_is_empty_list"])
            self.assertTrue(hv["raw_brief_non_empty"])
            self.assertEqual(hv["research_brief_keyword"], "jct adjudication uk")

            # Backward-compatible mode without --check-handoff omits handoff_validation
            buf_out_plain = io.StringIO()
            with (
                mock.patch.object(validator, "_fetch_api_token", return_value=secret_token),
                contextlib.redirect_stdout(buf_out_plain),
            ):
                rc_plain = validator.main([base_url, "redbuilt-websites", domain])
            self.assertEqual(rc_plain, 0)
            plain_report = json.loads(buf_out_plain.getvalue())
            self.assertNotIn("handoff_validation", plain_report)
            self.assertNotIn(secret_token, buf_out_plain.getvalue())

            # Strict assertion fails if first_party_evidence is altered/non-empty
            routes[f"/silo/site/{domain}/handoff-pages/page-0"]["body"]["user_input"][
                "first_party_evidence"
            ] = [{"type": "owner_statement", "statement": "fake", "source": "x"}]
            buf_out_bad = io.StringIO()
            with (
                mock.patch.object(validator, "_fetch_api_token", return_value=secret_token),
                contextlib.redirect_stdout(buf_out_bad),
                self.assertRaises(AssertionError),
            ):
                validator.main([base_url, "redbuilt-websites", domain, "--check-handoff"])
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
