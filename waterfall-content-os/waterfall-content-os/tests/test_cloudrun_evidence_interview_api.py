#!/usr/bin/env python3
"""Offline tests for Cloud Run Evidence Vault & Interactive Interview APIs in waterfall_v2_cloudrun_server.py (TASK-279)."""

from __future__ import annotations

import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import urllib.parse

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import waterfall_v2_cloudrun_server as srv  # noqa: E402


def _inline_construction_pages() -> list[dict]:
    return [
        {
            "url": "https://apexcosts.co.uk/",
            "title": "UK Construction Cost & Contract Consultancy | Apex Costs",
            "meta_description": "RICS chartered quantity surveyors advising UK contractors on NEC4 contracts.",
            "page_role": "home",
            "headings": ["Apex Costs Chartered Quantity Surveyors", "NEC4 Compensation Event Advisory"],
            "text_blocks": [
                "Apex Costs is a RICS chartered consultancy serving London and Manchester contractors since 2014.",
                "Our team has resolved 94% of NEC4 compensation event disputes without formal adjudication across 180 UK projects.",
            ],
            "json_ld": {
                "@context": "https://schema.org",
                "@type": "ProfessionalService",
                "name": "Apex Costs",
                "foundingDate": "2014",
                "areaServed": ["London", "Manchester"],
                "hasCredential": {"name": "RICS Regulated Practice #081245"},
                "aggregateRating": {"ratingValue": 4.9, "bestRating": 5, "reviewCount": 62},
            },
        },
        {
            "url": "https://apexcosts.co.uk/case-studies/rail-depot-nec4",
            "title": "Rail Depot NEC4 Recovery Case Study | Apex Costs",
            "page_role": "case_study",
            "headings": ["£1.8m Compensation Event Recovery on Midlands Rail Depot"],
            "text_blocks": [
                "Client case study: on a Midlands rail depot project we audited 37 early warning notices and recovered £1.8m in agreed variations within 6 weeks.",
            ],
        },
    ]


class _MockCloudRouter:
    def __init__(
        self,
        *,
        candidates: list[str] | None = None,
        content: str = "",
        error: Exception | None = None,
    ) -> None:
        self._candidates = list(candidates) if candidates is not None else []
        self._content = content
        self._error = error
        self.calls: list[dict] = []

    def select_candidates(self) -> list[str]:
        return list(self._candidates)

    def complete(self, messages: list[dict], *, model: str | None = None, temperature: float = 0.2) -> dict:
        self.calls.append({"messages": messages, "model": model, "temperature": temperature})
        if self._error is not None:
            raise self._error
        return {"content": self._content, "provider": "mock_cloud", "model": model or "mock-model"}


def _http_call(
    host: str,
    port: int,
    method: str,
    path: str,
    body: dict | None = None,
) -> tuple[int, dict]:
    conn = http.client.HTTPConnection(host, port, timeout=15)
    try:
        headers: dict[str, str] = {}
        payload: bytes | None = None
        if body is not None:
            payload = json.dumps(body, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
            headers["Content-Length"] = str(len(payload))
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, (json.loads(raw.decode("utf-8")) if raw.strip() else {})
    finally:
        conn.close()


@pytest.fixture()
def isolated_cloud_vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    vault_dir = tmp_path / "cloud_evidence_vault"
    monkeypatch.setattr(srv, "_LOCAL_STATE_STORE", None)
    monkeypatch.setattr(srv, "_EVIDENCE_LLM_ROUTER", None)
    monkeypatch.setenv("WATERFALL_EVIDENCE_VAULT_DIR", str(vault_dir))
    return vault_dir


def test_cloudrun_ingest_inline_pages_extracts_saves_vault_and_generates_tailored_questions(
    isolated_cloud_vault: Path,
) -> None:
    code, resp = srv.dispatch_request(
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "pages": _inline_construction_pages(),
        },
    )

    assert code == 200
    assert resp["status"] == "ok"
    assert resp["site_url"] == "https://apexcosts.co.uk"
    assert resp["domain"] == "apexcosts.co.uk"
    assert resp["pages_ingested"] == 2
    assert resp["blocked"] is False
    assert resp["generation_mode"] == "deterministic"
    assert resp["site_profile"]["brand_name"] == "Apex Costs"
    assert resp["site_profile"]["site_type"] == "professional_services"
    assert len(resp["extracted_evidence"]) >= 3
    assert all(item["verified"] is False for item in resp["extracted_evidence"])
    assert len(resp["questions"]) >= 3
    assert any("Apex Costs" in q["question"] for q in resp["questions"])
    assert any("NEC4 compensation event assessment" in q["question"] for q in resp["questions"])
    assert resp["readiness"]["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert resp["readiness"]["l6_502_status"] == "BLOCKED"
    assert (isolated_cloud_vault / "evidence_vault.sqlite3").is_file()
    json.dumps(resp, allow_nan=False)


def test_cloudrun_ingest_403_blocked_crawl_returns_graceful_fallback_hint(
    isolated_cloud_vault: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _sd, crawler_mod, _eie, _gate = srv._load_evidence_modules()

    def fake_blocked_crawl(site_url: str, max_pages: int = 8, timeout_seconds: float = 8.0) -> dict:
        return {
            "schema_version": crawler_mod.SCHEMA_VERSION,
            "mode": "web_crawl",
            "ok": False,
            "site_url": site_url,
            "blocked": True,
            "blocked_reason": f"HTTP 403 (Cloudflare/WAF blocked) at {site_url}",
            "fallback_hint": crawler_mod.FALLBACK_HINT,
            "pages": [],
            "page_count": 0,
            "roles_discovered": [],
            "attempted_urls": [site_url],
            "errors": [f"HTTP 403 (Cloudflare/WAF blocked) at {site_url}"],
            "zero_gcp": True,
        }

    monkeypatch.setattr(crawler_mod, "crawl_site_pages", fake_blocked_crawl)

    code, resp = srv.dispatch_request(
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://protected-cloud.co.uk",
            "keyword": "industrial electrical compliance",
            "crawl": True,
        },
    )

    assert code == 200
    assert resp["blocked"] is True
    assert "403" in resp["blocked_reason"]
    assert resp["fallback_hint"]
    assert resp["pages_ingested"] == 0
    assert len(resp["questions"]) >= 3


def test_cloudrun_ingest_use_ai_questions_mocked_router_and_offline_fallback(
    isolated_cloud_vault: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full_ai = json.dumps(
        {
            "questions": [
                {"category": "credential", "question": "Confirm Apex Costs RICS Firm #081245 scope for NEC4 advisory."},
                {"category": "case_study", "question": "Which NEC4 clause unlocked the £1.8m rail depot recovery?"},
                {"category": "process", "question": "What review stages does Apex Costs run on early warning notices?"},
                {"category": "testimonial", "question": "Can the Tier-2 civil contractor quote be attributed on-page?"},
                {"category": "policy", "question": "What PI insurance limit governs Apex Costs NEC4 mandates?"},
                {"category": "measurement", "question": "Over which years was the 94% non-adjudication rate measured?"},
                {"category": "pricing", "question": "How are Apex Costs fixed-fee NEC4 reviews scoped and priced?"},
                {"category": "team", "question": "Who leads NEC4 quantum modelling at Apex Costs?"},
            ]
        },
        allow_nan=False,
    )
    mock_router = _MockCloudRouter(candidates=["deepseek"], content=full_ai)
    monkeypatch.setattr(srv, "_EVIDENCE_LLM_ROUTER", mock_router)

    code_ai, resp_ai = srv.dispatch_request(
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "pages": _inline_construction_pages(),
            "use_ai_questions": True,
            "llm_model": "deepseek-chat",
        },
    )
    assert code_ai == 200
    assert resp_ai["generation_mode"] == "ai"
    assert resp_ai["llm_fallback_reason"] == ""
    assert len(mock_router.calls) == 1
    assert mock_router.calls[0]["model"] == "deepseek-chat"

    # Empty candidates -> graceful deterministic fallback
    monkeypatch.setattr(srv, "_EVIDENCE_LLM_ROUTER", _MockCloudRouter(candidates=[]))
    code_fb, resp_fb = srv.dispatch_request(
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "pages": _inline_construction_pages(),
            "use_ai_questions": True,
        },
    )
    assert code_fb == 200
    assert resp_fb["generation_mode"] == "deterministic"
    assert resp_fb["llm_fallback_reason"] == "no_local_llm_provider_configured"

    # Prohibited SFT model rejected with 400
    code_sft, resp_sft = srv.dispatch_request(
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "pages": [],
            "use_ai_questions": True,
            "llm_model": "legalai-sft-v19.6",
        },
    )
    assert code_sft == 400
    assert "SFT" in resp_sft["error"]


def test_cloudrun_interview_submit_compiles_persists_and_clears_l4_904_gate(
    isolated_cloud_vault: Path,
) -> None:
    c_ing, r_ing = srv.dispatch_request(
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "pages": _inline_construction_pages(),
        },
    )
    assert c_ing == 200

    approved_ext = dict(r_ing["extracted_evidence"][0], verified=True)
    c_sub, r_sub = srv.dispatch_request(
        "POST",
        "/v2/evidence/interview/submit",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "site_type": "professional_services",
            "qa_pairs": [
                {
                    "category": "measurement",
                    "answer": "94% of NEC4 compensation events settled without formal adjudication across 180 UK projects (2021-2025).",
                    "source": "Apex Commercial Register 2025",
                },
                {
                    "category": "case_study",
                    "answer": "Recovered £1.8m in agreed variations on a Midlands rail depot NEC4 contract within 6 weeks.",
                    "source": "https://apexcosts.co.uk/case-studies/rail-depot-nec4",
                },
                {"category": "pricing", "answer": "skip"},
            ],
            "verified_extracted": [approved_ext],
        },
    )

    assert c_sub == 200
    assert r_sub["evidence_count"] == 3
    assert r_sub["l4_904_status"] == "PASS"
    assert r_sub["l6_501_status"] == "PASS"
    assert r_sub["l6_501_score"] >= 75.0
    assert r_sub["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"
    assert r_sub["l6_502_status"] != "PUBLISHED"
    assert isinstance(r_sub["actionable_gaps"], list)

    # Re-ingest must NOT downgrade verified items back to unverified
    c_re, r_re = srv.dispatch_request(
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "pages": _inline_construction_pages(),
        },
    )
    assert c_re == 200
    assert r_re["readiness"]["l4_904_status"] == "PASS"


def test_cloudrun_vault_get_delete_and_core_health_over_live_http_handler(
    isolated_cloud_vault: Path,
) -> None:
    class _QuietHandler(srv.WaterfallV2Handler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _QuietHandler)
    host, port = httpd.server_address[:2]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        # Existing core endpoints stay 100% healthy
        c_h, b_h = _http_call(host, port, "GET", "/health")
        assert c_h == 200
        assert b_h["status"] == "ok"
        assert b_h["active_fields"] == 60

        c_a, b_a = _http_call(host, port, "GET", "/v2/column-wiring-audit?include_columns=false")
        assert c_a == 200
        assert b_a["audit_passed"] is True
        assert b_a["verified_columns"] == 60

        # Submit 3 verified items via HTTP POST
        c_sub, b_sub = _http_call(
            host,
            port,
            "POST",
            "/v2/evidence/interview/submit",
            body={
                "site_url": "https://apexcosts.co.uk",
                "site_type": "professional_services",
                "qa_pairs": [
                    {
                        "category": "credential",
                        "answer": "RICS Regulated Practice #081245 operating across London and Manchester since 2014.",
                        "source": "https://apexcosts.co.uk/about",
                    },
                    {
                        "category": "measurement",
                        "answer": "94% of NEC4 compensation events settled without adjudication across 180 projects.",
                        "source": "Internal Register 2025",
                    },
                    {
                        "category": "case_study",
                        "answer": "Recovered £1.8m on a Midlands rail depot NEC4 contract in 6 weeks.",
                        "source": "https://apexcosts.co.uk/case-studies",
                    },
                ],
            },
        )
        assert c_sub == 200
        assert b_sub["l4_904_status"] == "PASS"

        # GET /v2/evidence/vault (site list)
        c_list, b_list = _http_call(host, port, "GET", "/v2/evidence/vault")
        assert c_list == 200
        assert b_list["site_count"] == 1
        assert b_list["sites"][0]["domain"] == "apexcosts.co.uk"

        # GET /v2/evidence/vault?site_url=...&verified_only=true
        qs = urllib.parse.urlencode(
            {
                "site_url": "https://apexcosts.co.uk",
                "verified_only": "true",
                "site_type": "professional_services",
            }
        )
        c_get, b_get = _http_call(host, port, "GET", f"/v2/evidence/vault?{qs}")
        assert c_get == 200
        assert b_get["count"] == 3
        assert b_get["l4_904_status"] == "PASS"
        fp = b_get["items"][0]["fingerprint"]

        # DELETE /v2/evidence/vault?site_url=...&fingerprint=... via WaterfallV2Handler.do_DELETE
        del_qs = urllib.parse.urlencode(
            {
                "site_url": "https://apexcosts.co.uk",
                "fingerprint": fp,
                "site_type": "professional_services",
            }
        )
        c_del, b_del = _http_call(host, port, "DELETE", f"/v2/evidence/vault?{del_qs}")
        assert c_del == 200
        assert b_del["deleted"] is True
        assert b_del["remaining_count"] == 2
        assert b_del["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
        assert b_del["l6_502_status"] == "BLOCKED"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def test_cloudrun_evidence_validation_and_method_guards(isolated_cloud_vault: Path) -> None:
    assert srv.dispatch_request("GET", "/v2/evidence/ingest")[0] == 405
    assert srv.dispatch_request("GET", "/v2/evidence/interview/submit")[0] == 405
    assert srv.dispatch_request("POST", "/v2/evidence/vault", body={})[0] == 405

    for bad in (
        {},
        {"site_url": "http://[::1"},
        {"site_url": "http://example.com:99999"},
        {"site_url": "https://example.com", "pages": "not-a-list"},
        {"site_url": "https://example.com", "pages": ["not-a-dict"]},
        {"site_url": "https://example.com", "local_paths": ["../escape.html"]},
        {"site_url": "https://example.com", "crawl": "yes"},
        {"site_url": "https://example.com", "max_pages": True},
        {"site_url": "https://example.com", "timeout_seconds": float("nan")},
        {"site_url": "https://example.com", "site_type": "bad_type"},
    ):
        c, r = srv.dispatch_request("POST", "/v2/evidence/ingest", body=bad)
        assert c == 400, f"Expected 400 for {bad!r}, got {c}: {r}"
        json.dumps(r, allow_nan=False)

    assert srv.dispatch_request("POST", "/v2/evidence/interview/submit", body={"site_url": "https://a.com"})[0] == 400
    assert srv.dispatch_request("GET", "/v2/evidence/vault?site_url=http://[::1")[0] == 400
    assert srv.dispatch_request("GET", "/v2/evidence/vault?site_url=https://a.com&verified_only=maybe")[0] == 400
    assert srv.dispatch_request("DELETE", "/v2/evidence/vault?site_url=https://a.com")[0] == 400
    assert srv.dispatch_request("DELETE", "/v2/evidence/vault?fingerprint=abc")[0] == 400
