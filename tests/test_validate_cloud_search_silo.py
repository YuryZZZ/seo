#!/usr/bin/env python3
"""Offline unit tests for scripts/validate_cloud_search_silo.py (including handoff-bundle.zip verification)."""

from __future__ import annotations

import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sys
import threading
from typing import Any
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import validate_cloud_search_silo as vcss  # noqa: E402


def _make_zip_bytes(entries: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, val in entries.items():
            if isinstance(val, (bytes, bytearray)):
                zf.writestr(name, bytes(val))
            else:
                zf.writestr(name, json.dumps(val, allow_nan=False).encode("utf-8"))
    return buf.getvalue()


class TestValidateCloudSearchSilo(unittest.TestCase):
    """Offline tests for validate_cloud_search_silo helpers and --check-handoff ZIP checks."""

    def test_parse_args_defaults_and_check_handoff(self) -> None:
        ns_default = vcss.parse_args([])
        self.assertEqual(ns_default.base_url, vcss.DEFAULT_URL)
        self.assertEqual(ns_default.project, vcss.DEFAULT_PROJECT)
        self.assertEqual(ns_default.domain, vcss.DEFAULT_DOMAIN)
        self.assertFalse(ns_default.check_handoff)

        ns_custom = vcss.parse_args(
            ["https://example.run.app", "my-proj", "example.co.uk", "--check-handoff"]
        )
        self.assertEqual(ns_custom.base_url, "https://example.run.app")
        self.assertEqual(ns_custom.project, "my-proj")
        self.assertEqual(ns_custom.domain, "example.co.uk")
        self.assertTrue(ns_custom.check_handoff)

    def test_run_handoff_check_validates_map_page_and_bundle_zip(self) -> None:
        map_payload = {
            "site": "costsandcontracts.co.uk",
            "counts": {"pages": 2, "high": 1, "medium": 1, "low": 0},
            "pages": [
                {"page_id": "jct-payment-notice", "priority": "high"},
                {"page_id": "final-account-dispute", "priority": "medium"},
            ],
            "handoff_problems": {},
        }
        page1_payload = {
            "user_input": {
                "raw_brief": "Site: UK construction contracts consultancy. Main keyword: jct payment notice uk.",
                "first_party_evidence": [],
            },
            "research_brief": {
                "keyword": "jct payment notice uk",
                "own_domain": "costsandcontracts.co.uk",
            },
        }
        page2_payload = {
            "user_input": {
                "raw_brief": "Site: UK construction contracts consultancy. Main keyword: final account dispute.",
                "first_party_evidence": [],
            },
            "research_brief": {
                "keyword": "final account dispute",
                "own_domain": "costsandcontracts.co.uk",
            },
        }
        zip_state: dict[str, Any] = {
            "bytes": _make_zip_bytes(
                {
                    "content_map.json": map_payload,
                    "page-jct-payment-notice.json": page1_payload,
                    "page-final-account-dispute.json": page2_payload,
                }
            ),
            "problems_hdr": "0",
            "total_pages_hdr": "2",
        }
        seen_tokens: list[str | None] = []

        class _StubSiloHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                seen_tokens.append(self.headers.get("X-Silo-Token"))
                if self.path == "/silo/site/costsandcontracts.co.uk/handoff-map":
                    raw = gzip.compress(json.dumps(map_payload, allow_nan=False).encode("utf-8"))
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Encoding", "gzip")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                if self.path == "/silo/site/costsandcontracts.co.uk/handoff-pages/jct-payment-notice":
                    raw = json.dumps(page1_payload, allow_nan=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                if self.path == "/silo/site/costsandcontracts.co.uk/handoff-bundle.zip":
                    raw = bytes(zip_state["bytes"])
                    self.send_response(200)
                    self.send_header("Content-Type", "application/zip")
                    self.send_header("X-Handoff-Problems-Count", str(zip_state["problems_hdr"]))
                    self.send_header("X-Handoff-Total-Pages", str(zip_state["total_pages_hdr"]))
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                self.send_response(404)
                self.end_headers()

        srv = ThreadingHTTPServer(("127.0.0.1", 0), _StubSiloHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        base_url = f"http://127.0.0.1:{port}"
        try:
            res = vcss._run_handoff_check(base_url, "costsandcontracts.co.uk", "unit-test-token")
            summary = res["summary"]
            self.assertEqual(summary["handoff_map_http_status"], 200)
            self.assertEqual(summary["handoff_page_http_status"], 200)
            self.assertEqual(summary["handoff_zip_http_status"], 200)
            self.assertEqual(summary["handoff_zip_files_count"], 3)
            self.assertEqual(summary["handoff_zip_page_files_count"], 2)
            self.assertEqual(summary["handoff_zip_problems_header"], 0)
            self.assertEqual(summary["pages_count"], 2)
            self.assertTrue(summary["first_party_evidence_is_empty_list"])
            self.assertEqual(seen_tokens, ["unit-test-token", "unit-test-token", "unit-test-token"])

            # Non-zero X-Handoff-Problems-Count fails assertion
            zip_state["problems_hdr"] = "2"
            with self.assertRaises(AssertionError):
                vcss._run_handoff_check(base_url, "costsandcontracts.co.uk", "unit-test-token")
            zip_state["problems_hdr"] = "0"

            # Missing content_map.json fails assertion
            zip_state["bytes"] = _make_zip_bytes(
                {
                    "page-jct-payment-notice.json": page1_payload,
                    "page-final-account-dispute.json": page2_payload,
                }
            )
            with self.assertRaises(AssertionError):
                vcss._run_handoff_check(base_url, "costsandcontracts.co.uk", "unit-test-token")

            # Mismatched page-*.json count fails assertion
            zip_state["bytes"] = _make_zip_bytes(
                {
                    "content_map.json": map_payload,
                    "page-jct-payment-notice.json": page1_payload,
                }
            )
            with self.assertRaises(AssertionError):
                vcss._run_handoff_check(base_url, "costsandcontracts.co.uk", "unit-test-token")
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
