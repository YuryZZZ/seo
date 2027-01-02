"""Offline unit/integration tests for Search Silo <-> Waterfall v2 HANDOFF roundtrip checks in scripts/local_bridge_e2e.py."""

from __future__ import annotations

from contextlib import contextmanager, redirect_stdout
import copy
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sys
import threading
from typing import Any, Iterator
from unittest.mock import patch
import urllib.parse
import zipfile

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_bridge_e2e as bridge  # noqa: E402


TEST_DOMAIN = "costs-and-contracts.example.co.uk"
TEST_PAGE_ID = "page-adjudication-uk"


def _sample_handoff_map() -> dict[str, Any]:
    return {
        "site_domain": TEST_DOMAIN,
        "country": "gb",
        "generated_at": "2027-01-02T00:00:00Z",
        "pages": [
            {
                "page_id": TEST_PAGE_ID,
                "file": f"page-{TEST_PAGE_ID}.json",
                "label": "Construction Contract Adjudication UK",
                "priority": "high",
                "keyword": "construction contract adjudication uk",
                "country": "gb",
                "problems_count": 0,
                "valid": True,
            },
            {
                "page_id": "page-jct-payment-notice",
                "file": "page-jct-payment-notice.json",
                "label": "JCT Payment Notice Guide",
                "priority": "medium",
                "keyword": "jct payment notice",
                "country": "gb",
                "problems_count": 0,
                "valid": True,
            },
        ],
        "handoff_problems": {},
        "counts": {
            "total_pages": 2,
            "high": 1,
            "medium": 1,
            "low": 0,
            "valid_pages": 2,
            "handoff_problems_count": 0,
        },
    }


def _sample_handoff_page() -> dict[str, Any]:
    return {
        "_meta": {
            "label": "Construction Contract Adjudication UK",
            "created_at": "2027-01-02T00:00:00Z",
            "map_page": TEST_PAGE_ID,
            "priority": "high",
            "synthetic": True,
        },
        "user_input": {
            "raw_brief": "Write a comprehensive UK statutory adjudication guide covering HGCRA 1996 and 28-day timetables.",
            "site_url": f"https://{TEST_DOMAIN}/services/construction-contract-adjudication",
            "first_party_evidence": [],
        },
        "research_brief": {
            "keyword": "construction contract adjudication uk",
            "own_domain": TEST_DOMAIN,
            "country": "gb",
            "generated_at": "2027-01-02T00:00:00Z",
            "data_completeness": {
                "serp": True,
                "competitor_pages": True,
                "owned_metrics": True,
                "ai_citations": True,
            },
            "serp": {"engines": {"google": [{"position": 1, "title": "HGCRA 1996 Guide", "url": "https://rival.invalid/1"}]}},
            "own": {"search_console": {"clicks": 42, "impressions": 1280}},
            "competitors": [{"url": "https://rival.invalid/1", "word_count": 1850}],
            "benchmark": {"target_word_count": 2000},
            "gaps": ["Add TCC enforcement timeline table"],
            "ai_citations": {"perplexity": {"cited": True}},
            "missing_data": [],
        },
    }


def _build_sample_handoff_zip(
    handoff_map: dict[str, Any],
    handoff_page: dict[str, Any],
    *,
    include_content_map: bool = True,
    include_pages: bool = True,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if include_content_map:
            zf.writestr(
                "content_map.json",
                json.dumps(handoff_map, allow_nan=False).encode("utf-8"),
            )
        if include_pages:
            for entry in handoff_map.get("pages") or []:
                pid = str(entry.get("page_id") or "").strip()
                if not pid:
                    continue
                if pid == TEST_PAGE_ID:
                    page_payload = handoff_page
                else:
                    page_payload = copy.deepcopy(handoff_page)
                    page_payload["_meta"]["map_page"] = pid
                    page_payload["research_brief"]["keyword"] = str(
                        entry.get("keyword") or "jct payment notice"
                    )
                zf.writestr(
                    f"page-{pid}.json",
                    json.dumps(page_payload, allow_nan=False).encode("utf-8"),
                )
    return buf.getvalue()


@contextmanager
def _stub_handoff_servers(
    *,
    silo_map: dict[str, Any] | None = None,
    silo_page: dict[str, Any] | None = None,
    wf_map: dict[str, Any] | None = None,
    wf_page: dict[str, Any] | None = None,
    silo_gzip: bool = True,
    wf_gzip: bool = False,
    silo_error: tuple[int, str] | None = None,
    wf_error: tuple[int, str] | None = None,
    silo_zip_bytes: bytes | None = None,
    silo_zip_error: tuple[int, str] | None = None,
) -> Iterator[dict[str, Any]]:
    silo_requests: list[dict[str, Any]] = []
    wf_requests: list[dict[str, Any]] = []

    map_silo = _sample_handoff_map() if silo_map is None else silo_map
    page_silo = _sample_handoff_page() if silo_page is None else silo_page
    map_wf = _sample_handoff_map() if wf_map is None else wf_map
    page_wf = _sample_handoff_page() if wf_page is None else wf_page
    zip_silo = _build_sample_handoff_zip(map_silo, page_silo) if silo_zip_bytes is None else silo_zip_bytes

    encoded_domain = urllib.parse.quote(TEST_DOMAIN, safe="")
    encoded_page_id = urllib.parse.quote(TEST_PAGE_ID, safe="")

    class SiloHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            silo_requests.append(
                {
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                }
            )
            if silo_error is not None:
                code, msg = silo_error
                raw = msg.encode("utf-8")
                if silo_gzip:
                    raw = gzip.compress(raw)
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                if silo_gzip:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if self.path == f"/silo/site/{encoded_domain}/handoff-bundle.zip":
                if silo_zip_error is not None:
                    code, msg = silo_zip_error
                    raw = msg.encode("utf-8")
                    if silo_gzip:
                        raw = gzip.compress(raw)
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    if silo_gzip:
                        self.send_header("Content-Encoding", "gzip")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

                raw = gzip.compress(zip_silo) if silo_gzip else zip_silo
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header(
                    "X-Handoff-Total-Pages",
                    str(len(map_silo.get("pages") or [])),
                )
                self.send_header(
                    "X-Handoff-Problems-Count",
                    str((map_silo.get("counts") or {}).get("handoff_problems_count", 0)),
                )
                if silo_gzip:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if self.path == f"/silo/site/{encoded_domain}/handoff-map":
                payload = map_silo
                status = 200
            elif self.path == f"/silo/site/{encoded_domain}/handoff-pages/{encoded_page_id}":
                payload = page_silo
                status = 200
            else:
                payload = {"error": f"Unexpected Silo path: {self.path}"}
                status = 404

            raw = json.dumps(payload, allow_nan=False).encode("utf-8")
            if silo_gzip:
                raw = gzip.compress(raw)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if silo_gzip:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    class WaterfallHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            split = urllib.parse.urlsplit(self.path)
            qs = {k: v[-1] for k, v in urllib.parse.parse_qs(split.query).items() if v}
            wf_requests.append(
                {
                    "path": self.path,
                    "clean_path": split.path,
                    "query": qs,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                }
            )
            if wf_error is not None:
                code, msg = wf_error
                raw = msg.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if split.path == "/v2/handoff/map" and qs.get("domain") == TEST_DOMAIN:
                payload = map_wf
                status = 200
            elif (
                split.path == "/v2/handoff/page"
                and qs.get("domain") == TEST_DOMAIN
                and qs.get("page_id") == TEST_PAGE_ID
            ):
                payload = page_wf
                status = 200
            else:
                payload = {"error": f"Unexpected Waterfall path: {self.path}"}
                status = 404

            raw = json.dumps(payload, allow_nan=False).encode("utf-8")
            if wf_gzip:
                raw = gzip.compress(raw)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if wf_gzip:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    silo_srv = ThreadingHTTPServer(("127.0.0.1", 0), SiloHandler)
    wf_srv = ThreadingHTTPServer(("127.0.0.1", 0), WaterfallHandler)
    silo_thread = threading.Thread(target=silo_srv.serve_forever, daemon=True)
    wf_thread = threading.Thread(target=wf_srv.serve_forever, daemon=True)
    silo_thread.start()
    wf_thread.start()
    try:
        yield {
            "silo_url": f"http://127.0.0.1:{silo_srv.server_address[1]}",
            "waterfall_url": f"http://127.0.0.1:{wf_srv.server_address[1]}",
            "silo_requests": silo_requests,
            "wf_requests": wf_requests,
        }
    finally:
        silo_srv.shutdown()
        silo_srv.server_close()
        wf_srv.shutdown()
        wf_srv.server_close()
        silo_thread.join(timeout=5)
        wf_thread.join(timeout=5)


class TestLocalBridgeHandoffRoundtrip:
    def test_pass_case_gzip_decompression_and_verbatim_parity(self) -> None:
        token = "silo-pass-token-123456"
        with _stub_handoff_servers(silo_gzip=True, wf_gzip=False) as ctx:
            result = bridge.run_handoff_roundtrip_check(
                ctx["silo_url"],
                ctx["waterfall_url"],
                TEST_DOMAIN,
                silo_token=token,
                timeout=10.0,
            )

        assert result["ok"] is True
        assert result["errors"] == []
        assert result["domain"] == TEST_DOMAIN
        assert result["first_page_id"] == TEST_PAGE_ID
        assert result["pages_count"] == 2
        assert result["waterfall_pages_count"] == 2
        assert result["pages_count_matched"] is True
        assert result["silo_handoff_problems_count"] == 0
        assert result["waterfall_handoff_problems_count"] == 0
        assert result["handoff_problems_zero"] is True
        assert result["user_input_matched"] is True
        assert result["research_brief_matched"] is True
        assert result["first_party_evidence_untouched"] is True
        assert result["raw_brief_non_empty"] is True
        assert result["keyword"] == "construction contract adjudication uk"
        assert result["keyword_non_empty"] is True
        assert result["zip_bundle_ok"] is True
        assert result["zip_bytes"] > 0
        assert result["zip_files_count"] == 3
        assert result["gzip_decoded"] == {
            "silo_map": True,
            "silo_page": True,
            "waterfall_map": False,
            "waterfall_page": False,
        }
        assert result["http_statuses"] == {
            "silo_map": 200,
            "silo_page": 200,
            "waterfall_map": 200,
            "waterfall_page": 200,
        }
        assert len(ctx["silo_requests"]) == 3
        for req in ctx["silo_requests"]:
            assert "gzip" in req["headers"].get("accept-encoding", "").lower()
            assert req["headers"].get("x-silo-token") == token
            assert req["headers"].get("authorization") == f"Bearer {token}"
        assert len(ctx["wf_requests"]) == 2
        for req in ctx["wf_requests"]:
            assert "x-silo-token" not in req["headers"]
            assert "authorization" not in req["headers"]

    def test_fail_case_altered_first_party_evidence(self) -> None:
        altered_wf_page = copy.deepcopy(_sample_handoff_page())
        altered_wf_page["user_input"]["first_party_evidence"] = [
            {"type": "fabricated", "statement": "Should never be invented"}
        ]
        with _stub_handoff_servers(wf_page=altered_wf_page) as ctx:
            result = bridge.run_handoff_roundtrip_check(
                ctx["silo_url"],
                ctx["waterfall_url"],
                TEST_DOMAIN,
            )

        assert result["ok"] is False
        assert result["user_input_matched"] is False
        assert result["first_party_evidence_untouched"] is False
        joined_errors = " ".join(result["errors"])
        assert "first_party_evidence" in joined_errors

    def test_fail_case_nonzero_handoff_problems(self) -> None:
        bad_silo_map = copy.deepcopy(_sample_handoff_map())
        bad_silo_map["handoff_problems"] = {f"page-{TEST_PAGE_ID}.json": ["Missing statutory deadline section."]}
        bad_silo_map["counts"]["handoff_problems_count"] = 1
        with _stub_handoff_servers(silo_map=bad_silo_map) as ctx:
            result = bridge.run_handoff_roundtrip_check(
                ctx["silo_url"],
                ctx["waterfall_url"],
                TEST_DOMAIN,
            )

        assert result["ok"] is False
        assert result["silo_handoff_problems_count"] == 1
        assert result["handoff_problems_zero"] is False
        joined_errors = " ".join(result["errors"])
        assert "handoff_problems" in joined_errors

    def test_token_redacted_in_error_text(self) -> None:
        secret_token = "super-secret-silo-token-998877"
        err_payload = json.dumps(
            {
                "error": f"Unauthorized token={secret_token} Authorization: Bearer {secret_token} X-Silo-Token: {secret_token}",
            },
            allow_nan=False,
        )
        with _stub_handoff_servers(silo_gzip=True, silo_error=(401, err_payload)) as ctx:
            result = bridge.run_handoff_roundtrip_check(
                ctx["silo_url"],
                ctx["waterfall_url"],
                TEST_DOMAIN,
                silo_token=secret_token,
            )

        assert result["ok"] is False
        serialized = json.dumps(result, allow_nan=False)
        assert secret_token not in serialized
        assert "[REDACTED]" in serialized

    def test_fail_case_zip_missing_content_map_or_page_file(self) -> None:
        missing_map_zip = _build_sample_handoff_zip(
            _sample_handoff_map(),
            _sample_handoff_page(),
            include_content_map=False,
            include_pages=True,
        )
        with _stub_handoff_servers(silo_zip_bytes=missing_map_zip) as ctx:
            res_no_map = bridge.run_handoff_roundtrip_check(
                ctx["silo_url"],
                ctx["waterfall_url"],
                TEST_DOMAIN,
            )
        assert res_no_map["ok"] is False
        assert res_no_map["zip_bundle_ok"] is False
        assert res_no_map["zip_bytes"] == len(missing_map_zip)
        assert res_no_map["zip_files_count"] == 2
        assert "content_map.json" in " ".join(res_no_map["errors"])

        missing_page_zip = _build_sample_handoff_zip(
            _sample_handoff_map(),
            _sample_handoff_page(),
            include_content_map=True,
            include_pages=False,
        )
        with _stub_handoff_servers(silo_zip_bytes=missing_page_zip) as ctx:
            res_no_page = bridge.run_handoff_roundtrip_check(
                ctx["silo_url"],
                ctx["waterfall_url"],
                TEST_DOMAIN,
            )
        assert res_no_page["ok"] is False
        assert res_no_page["zip_bundle_ok"] is False
        assert res_no_page["zip_bytes"] == len(missing_page_zip)
        assert res_no_page["zip_files_count"] == 1
        assert f"page-{TEST_PAGE_ID}.json" in " ".join(res_no_page["errors"])

    def test_fail_case_zip_fabricated_evidence_or_mismatched_brief(self) -> None:
        bad_zip_page = copy.deepcopy(_sample_handoff_page())
        bad_zip_page["user_input"]["first_party_evidence"] = [{"fabricated": True}]
        bad_zip_bytes = _build_sample_handoff_zip(_sample_handoff_map(), bad_zip_page)
        with _stub_handoff_servers(silo_zip_bytes=bad_zip_bytes) as ctx:
            res_ev = bridge.run_handoff_roundtrip_check(
                ctx["silo_url"],
                ctx["waterfall_url"],
                TEST_DOMAIN,
            )
        assert res_ev["ok"] is False
        assert res_ev["zip_bundle_ok"] is False
        assert "first_party_evidence" in " ".join(res_ev["errors"])

        bad_brief_page = copy.deepcopy(_sample_handoff_page())
        bad_brief_page["research_brief"]["keyword"] = "mutated keyword"
        bad_brief_zip = _build_sample_handoff_zip(_sample_handoff_map(), bad_brief_page)
        with _stub_handoff_servers(silo_zip_bytes=bad_brief_zip) as ctx:
            res_brief = bridge.run_handoff_roundtrip_check(
                ctx["silo_url"],
                ctx["waterfall_url"],
                TEST_DOMAIN,
            )
        assert res_brief["ok"] is False
        assert res_brief["zip_bundle_ok"] is False
        assert "research_brief" in " ".join(res_brief["errors"])

    def test_fail_case_zip_http_error_redacts_secret_token(self) -> None:
        secret_token = "zip-secret-silo-token-554433"
        err_payload = json.dumps(
            {
                "error": f"Unauthorized token={secret_token} Bearer {secret_token}",
            },
            allow_nan=False,
        )
        with _stub_handoff_servers(silo_gzip=True, silo_zip_error=(401, err_payload)) as ctx:
            result = bridge.run_handoff_roundtrip_check(
                ctx["silo_url"],
                ctx["waterfall_url"],
                TEST_DOMAIN,
                silo_token=secret_token,
            )
        assert result["ok"] is False
        assert result["zip_bundle_ok"] is False
        assert result["zip_bytes"] == 0
        assert result["zip_files_count"] == 0
        serialized = json.dumps(result, allow_nan=False)
        assert secret_token not in serialized
        assert "[REDACTED]" in serialized

    def test_mock_fetch_handoff_bundle_zip_called_and_corrupt_zip_rejected(self) -> None:
        silo_bridge_mod = bridge._load_silo_bridge_module()
        valid_zip = _build_sample_handoff_zip(_sample_handoff_map(), _sample_handoff_page())

        with _stub_handoff_servers() as ctx:
            with patch.object(
                silo_bridge_mod,
                "fetch_handoff_bundle_zip",
                return_value=(valid_zip, {"zip_bytes": len(valid_zip), "files_count": 3}),
            ) as mock_fetch:
                ok_res = bridge.run_handoff_roundtrip_check(
                    ctx["silo_url"],
                    ctx["waterfall_url"],
                    TEST_DOMAIN,
                    silo_token="mock-token-123",
                )
            mock_fetch.assert_called_once()
            call_args, call_kwargs = mock_fetch.call_args
            assert call_args[0] == TEST_DOMAIN
            assert call_kwargs["silo_url"] == ctx["silo_url"]
            assert call_kwargs["silo_token"] == "mock-token-123"
            assert ok_res["ok"] is True
            assert ok_res["zip_bundle_ok"] is True
            assert ok_res["zip_bytes"] == len(valid_zip)
            assert ok_res["zip_files_count"] == 3

            with patch.object(
                silo_bridge_mod,
                "fetch_handoff_bundle_zip",
                return_value=(b"not-a-valid-zip", {"zip_bytes": 15, "files_count": 0}),
            ):
                bad_res = bridge.run_handoff_roundtrip_check(
                    ctx["silo_url"],
                    ctx["waterfall_url"],
                    TEST_DOMAIN,
                )
            assert bad_res["ok"] is False
            assert bad_res["zip_bundle_ok"] is False
            assert bad_res["zip_bytes"] == len(b"not-a-valid-zip")
            assert bad_res["zip_files_count"] == 0
            assert "invalid archive" in " ".join(bad_res["errors"])

    def test_cli_help_and_check_handoff_flag_compatibility(self, tmp_path: Path) -> None:
        help_buf = io.StringIO()
        with redirect_stdout(help_buf):
            with pytest.raises(SystemExit) as exc_info:
                bridge.build_parser().parse_args(["--help"])
        assert exc_info.value.code == 0
        help_text = help_buf.getvalue()
        assert "--check-handoff" in help_text
        assert "--silo-url" in help_text
        assert "--waterfall-url" in help_text
        assert "--domain" in help_text
        assert "--json" in help_text
        assert "--runtime-dir" in help_text

        default_args = bridge.build_parser().parse_args([])
        assert default_args.check_handoff is False
        assert default_args.domain == bridge.COSTS_CONTRACTS_DOMAIN

        stub_step1 = {
            "stage": "step1_search_silo_brief",
            "ok": True,
            "elapsed_ms": 1.0,
            "research_brief_path": str(tmp_path / "brief.json"),
            "research_brief_sha256": "a" * 64,
            "synthetic_demo": True,
            "studio_cross_nav": {"ok": True, "endpoint": "/"},
        }
        stub_step2 = {
            "stage": "step2_waterfall_generate",
            "ok": True,
            "elapsed_ms": 1.0,
            "http_status": 200,
            "ssr_html_bytes": 100,
            "markdown_bytes": 50,
            "local_state_store": {"persisted_files_verified": ["a", "b", "c"]},
            "local_http_endpoints": {"studio": {"ok": True, "endpoint": "/v2/studio"}},
        }
        stub_artifacts = {
            "masterpiece_page_ssr_html": "<html><body>ok</body></html>",
            "masterpiece_page_md": "# ok",
        }
        stub_step3 = {
            "stage": "step3_root_seo_validation",
            "ok": True,
            "elapsed_ms": 1.0,
            "endpoints": {
                "validation_audit": {"ok": True, "seo_quality_score": 90},
                "geo_optimizer_audit": {"ok": True, "composite_geo_score": 88},
                "content_audit": {"ok": True, "overall_score": 89},
                "dashboard_cross_nav": {"ok": True, "endpoint": "/dashboard"},
            },
        }

        with (
            patch.object(bridge, "run_step1_search_silo_brief", return_value=stub_step1),
            patch.object(bridge, "run_step2_waterfall_generate", return_value=(stub_step2, stub_artifacts)),
            patch.object(bridge, "run_step3_root_seo_validation", return_value=stub_step3),
        ):
            # Default run without --check-handoff must NOT include handoff_roundtrip
            default_buf = io.StringIO()
            with redirect_stdout(default_buf):
                default_rc = bridge.main(["--json", "--runtime-dir", str(tmp_path)])
            assert default_rc == 0
            default_report = json.loads(default_buf.getvalue())
            assert "handoff_roundtrip" not in default_report

            # --check-handoff pass case -> exit 0 and includes handoff_roundtrip
            with _stub_handoff_servers(silo_gzip=True) as ctx:
                pass_buf = io.StringIO()
                with redirect_stdout(pass_buf):
                    pass_rc = bridge.main(
                        [
                            "--json",
                            "--runtime-dir",
                            str(tmp_path),
                            "--check-handoff",
                            "--silo-url",
                            ctx["silo_url"],
                            "--waterfall-url",
                            ctx["waterfall_url"],
                            "--domain",
                            TEST_DOMAIN,
                        ]
                    )
                assert pass_rc == 0
                pass_report = json.loads(pass_buf.getvalue())
                assert pass_report["ok"] is True
                assert pass_report["handoff_roundtrip"]["ok"] is True
                assert pass_report["handoff_roundtrip"]["first_party_evidence_untouched"] is True
                assert pass_report["handoff_roundtrip"]["zip_bundle_ok"] is True
                assert pass_report["handoff_roundtrip"]["zip_bytes"] > 0
                assert pass_report["handoff_roundtrip"]["zip_files_count"] == 3

            # --check-handoff fail case -> exit 1 and includes handoff_roundtrip with ok=False
            bad_wf_page = copy.deepcopy(_sample_handoff_page())
            bad_wf_page["user_input"]["first_party_evidence"] = ["tampered"]
            with _stub_handoff_servers(wf_page=bad_wf_page) as ctx:
                fail_buf = io.StringIO()
                with redirect_stdout(fail_buf):
                    fail_rc = bridge.main(
                        [
                            "--json",
                            "--runtime-dir",
                            str(tmp_path),
                            "--check-handoff",
                            "--silo-url",
                            ctx["silo_url"],
                            "--waterfall-url",
                            ctx["waterfall_url"],
                            "--domain",
                            TEST_DOMAIN,
                        ]
                    )
                assert fail_rc == 1
                fail_report = json.loads(fail_buf.getvalue())
                assert fail_report["ok"] is False
                assert fail_report["status"] == "error"
                assert fail_report["handoff_roundtrip"]["ok"] is False
