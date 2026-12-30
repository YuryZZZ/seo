#!/usr/bin/env python3
"""Offline tests for Evidence Vault & Interactive Interview HTTP APIs in run_local_waterfall_server.py (TASK-270)."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import sys
import threading
import urllib.parse

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from local_state_store import LocalStateStore  # noqa: E402
import run_local_waterfall_server as rls  # noqa: E402
import site_evidence_crawler  # noqa: E402


def _write_sample_site_files(base_dir: Path) -> Path:
    site_dir = base_dir / "apexcosts_drop"
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "index.html").write_text(
        """<!DOCTYPE html>
<html lang="en">
<head>
  <title>UK Construction Cost &amp; Contract Consultancy | Apex Costs</title>
  <meta name="description" content="RICS chartered quantity surveyors advising UK contractors on NEC4 contracts.">
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "ProfessionalService",
    "name": "Apex Costs",
    "foundingDate": "2014",
    "areaServed": ["London", "Manchester"],
    "hasCredential": {"name": "RICS Regulated Practice #081245"},
    "aggregateRating": {"ratingValue": 4.9, "bestRating": 5, "reviewCount": 62}
  }
  </script>
</head>
<body>
  <h1>Apex Costs Chartered Quantity Surveyors</h1>
  <p>Our team has resolved 94% of NEC4 compensation event disputes without adjudication across 180 UK projects.</p>
</body>
</html>
""",
        encoding="utf-8",
    )
    (site_dir / "case-studies.md").write_text(
        """---
title: Rail Depot NEC4 Recovery Case Study
page_role: case_study
---
# £1.8m Compensation Event Recovery on Midlands Rail Depot

Client case study: on a Midlands rail depot project we audited 37 early warning notices and recovered £1.8m in agreed variations within 6 weeks.
""",
        encoding="utf-8",
    )
    return site_dir


def _http_call(
    host: str,
    port: int,
    method: str,
    path: str,
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], dict]:
    conn = http.client.HTTPConnection(host, port, timeout=15)
    try:
        req_headers = dict(headers or {})
        payload_bytes: bytes | None = None
        if body is not None:
            payload_bytes = json.dumps(body, allow_nan=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
            req_headers["Content-Length"] = str(len(payload_bytes))
        conn.request(method, path, body=payload_bytes, headers=req_headers)
        resp = conn.getresponse()
        raw = resp.read()
        resp_hdrs = {k.lower(): v for k, v in resp.getheaders()}
        parsed = json.loads(raw.decode("utf-8")) if raw.strip() else {}
        return resp.status, resp_hdrs, parsed
    finally:
        conn.close()


def test_ingest_local_file_drop_extracts_evidence_saves_vault_and_generates_tailored_questions(
    tmp_path: Path,
) -> None:
    store = LocalStateStore(tmp_path / "state")
    smod = rls.load_local_server_module(store)
    drop_dir = _write_sample_site_files(tmp_path)

    code, resp = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "local_paths": [str(drop_dir)],
        },
    )

    assert code == 200
    assert resp["status"] == "ok"
    assert resp["zero_gcp"] is True
    assert resp["site_url"] == "https://apexcosts.co.uk"
    assert resp["pages_ingested"] == 2
    assert resp["blocked"] is False
    assert resp["blocked_reason"] == ""
    assert resp["site_profile"]["brand_name"] == "Apex Costs"
    assert resp["site_profile"]["site_type"] == "professional_services"
    assert len(resp["extracted_evidence"]) >= 3
    assert all(item["verified"] is False for item in resp["extracted_evidence"])
    assert len(resp["questions"]) >= 3
    assert any("Apex Costs" in q["question"] for q in resp["questions"])
    assert any("NEC4 compensation event assessment" in q["question"] for q in resp["questions"])
    assert resp["session_id"] >= 1
    # Unverified candidates alone must NOT pass L4-904
    assert resp["readiness"]["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
    assert resp["readiness"]["l6_502_status"] == "BLOCKED"

    # Persisted into LocalStateStore vault (unverified) + interview session
    vault = store.get_site_evidence("https://apexcosts.co.uk", verified_only=False)
    assert vault["total_count"] >= 3
    assert vault["verified_count"] == 0
    latest = store.get_latest_interview_session("https://apexcosts.co.uk", keyword="NEC4 compensation event assessment")
    assert latest is not None
    assert latest["status"] == "in_progress"
    assert len(latest["questions"]) == len(resp["questions"])

    # Strict RFC-8259 serializable
    json.dumps(resp, allow_nan=False)


def test_ingest_403_blocked_crawl_returns_graceful_fallback_hint_and_tailored_questions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = LocalStateStore(tmp_path / "state")
    smod = rls.load_local_server_module(store)

    def fake_blocked_crawl(site_url: str, max_pages: int = 8, timeout_seconds: float = 8.0) -> dict:
        return {
            "schema_version": site_evidence_crawler.SCHEMA_VERSION,
            "mode": "web_crawl",
            "ok": False,
            "site_url": site_url,
            "blocked": True,
            "blocked_reason": f"HTTP 403 (Cloudflare/WAF blocked) at {site_url}",
            "fallback_hint": site_evidence_crawler.FALLBACK_HINT,
            "pages": [],
            "page_count": 0,
            "roles_discovered": [],
            "attempted_urls": [site_url],
            "errors": [f"HTTP 403 (Cloudflare/WAF blocked) at {site_url}"],
            "zero_gcp": True,
        }

    monkeypatch.setattr(site_evidence_crawler, "crawl_site_pages", fake_blocked_crawl)

    code, resp = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://blocked-site.co.uk",
            "keyword": "commercial electrical inspection",
            "crawl": True,
        },
    )

    assert code == 200
    assert resp["blocked"] is True
    assert "403" in resp["blocked_reason"]
    assert "Local File Drop" in resp["fallback_hint"]
    assert resp["pages_ingested"] == 0
    assert len(resp["questions"]) >= 3
    assert any("commercial electrical inspection" in q["question"] for q in resp["questions"])


def test_interview_submit_compiles_persists_verified_evidence_and_preserves_verified_on_reingest(
    tmp_path: Path,
) -> None:
    store = LocalStateStore(tmp_path / "state")
    smod = rls.load_local_server_module(store)
    drop_dir = _write_sample_site_files(tmp_path)

    # Step 1: Ingest local pages
    code1, ingest_resp = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "local_paths": [str(drop_dir)],
        },
    )
    assert code1 == 200

    # Approve one extracted candidate and reject another
    approved_ext = dict(ingest_resp["extracted_evidence"][0], verified=True)
    rejected_ext = {
        "type": "testimonial",
        "statement": "Unverified claim that must stay excluded.",
        "source": "https://apexcosts.co.uk/reviews",
        "verified": False,
    }

    # Step 2: Submit interview answers + verified extracted item
    code2, submit_resp = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/interview/submit",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "site_type": "professional_services",
            "qa_pairs": [
                {
                    "category": "measurement",
                    "question": "What measured outcome have you recorded?",
                    "answer": "94% of NEC4 compensation events settled without formal adjudication across 180 UK projects (2021-2025).",
                    "source": "Apex Commercial Register 2025",
                },
                {
                    "category": "case_study",
                    "question": "Share one concrete client case study.",
                    "answer": "Recovered £1.8m in agreed variations on a Midlands rail depot NEC4 contract within 6 weeks.",
                    "source": "https://apexcosts.co.uk/case-studies",
                },
                {"category": "pricing", "answer": "skip"},
                {"category": "process", "answer": ""},
            ],
            "verified_extracted": [approved_ext, rejected_ext],
        },
    )

    assert code2 == 200
    assert submit_resp["status"] == "ok"
    assert submit_resp["evidence_count"] == 3
    assert submit_resp["l4_904_status"] == "PASS"
    assert submit_resp["l6_501_status"] == "PASS"
    assert submit_resp["l6_501_score"] >= 75.0
    assert submit_resp["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"
    assert submit_resp["l6_502_status"] != "PUBLISHED"
    assert submit_resp["compiled"]["skipped_answers_count"] == 2
    assert len(submit_resp["compiled"]["sha256"]) == 64
    for item in submit_resp["first_party_evidence"]:
        assert list(item.keys()) == ["type", "statement", "source"]
        assert "Unverified claim" not in item["statement"]

    latest = store.get_latest_interview_session("https://apexcosts.co.uk", keyword="NEC4 compensation event assessment")
    assert latest is not None
    assert latest["status"] == "completed"

    # Step 3: Re-ingesting the same folder must NOT downgrade verified items back to unverified!
    code3, reingest_resp = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "local_paths": [str(drop_dir)],
        },
    )
    assert code3 == 200
    assert reingest_resp["readiness"]["l4_904_status"] == "PASS"
    assert store.get_site_evidence("https://apexcosts.co.uk", verified_only=True)["count"] == 3


def test_vault_get_list_detail_and_delete_over_live_local_http(tmp_path: Path) -> None:
    httpd, _store, _smod = rls.create_local_server(
        host="127.0.0.1",
        port=0,
        state_dir=tmp_path / "http_state",
        load_env=False,
        quiet=True,
    )
    host, port = httpd.server_address[:2]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        # Submit verified evidence for 2 distinct sites over HTTP
        c1, _h1, b1 = _http_call(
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
                        "answer": "RICS Regulated Practice #081245 operating in London and Manchester since 2014.",
                        "source": "https://apexcosts.co.uk/about",
                    },
                    {
                        "category": "case_study",
                        "answer": "Recovered £1.8m on a Midlands rail depot NEC4 contract within 6 weeks.",
                        "source": "https://apexcosts.co.uk/case-studies",
                    },
                    {
                        "category": "measurement",
                        "answer": "94% of compensation events settled without formal adjudication across 180 projects.",
                        "source": "Internal Register 2025",
                    },
                ],
            },
        )
        assert c1 == 200
        assert b1["l4_904_status"] == "PASS"

        c2, _h2, _b2 = _http_call(
            host,
            port,
            "POST",
            "/v2/evidence/interview/submit",
            body={
                "site_url": "https://metricpulse.io",
                "site_type": "b2b_saas",
                "qa_pairs": [
                    {
                        "category": "measurement",
                        "answer": "99.98% measured SLA uptime across 4.2B daily API telemetry events.",
                        "source": "https://metricpulse.io/status",
                    }
                ],
            },
        )
        assert c2 == 200

        # GET /v2/evidence/vault (site list)
        c_list, _hl, b_list = _http_call(host, port, "GET", "/v2/evidence/vault")
        assert c_list == 200
        assert b_list["site_count"] == 2
        assert {s["domain"] for s in b_list["sites"]} == {"apexcosts.co.uk", "metricpulse.io"}

        # GET /v2/evidence/vault?site_url=...&verified_only=true
        qs = urllib.parse.urlencode(
            {
                "site_url": "https://apexcosts.co.uk",
                "verified_only": "true",
                "site_type": "professional_services",
            }
        )
        c_get, _hg, b_get = _http_call(host, port, "GET", f"/v2/evidence/vault?{qs}")
        assert c_get == 200
        assert b_get["count"] == 3
        assert b_get["l4_904_status"] == "PASS"
        assert b_get["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"
        fp_to_delete = b_get["items"][0]["fingerprint"]

        # OPTIONS preflight allows DELETE from localhost origin
        c_opt, h_opt, _ = _http_call(
            host,
            port,
            "OPTIONS",
            "/v2/evidence/vault",
            headers={"Origin": "http://127.0.0.1:8088"},
        )
        assert c_opt == 204
        assert "DELETE" in h_opt.get("access-control-allow-methods", "")

        # DELETE /v2/evidence/vault?site_url=...&fingerprint=...
        del_qs = urllib.parse.urlencode(
            {
                "site_url": "https://apexcosts.co.uk",
                "fingerprint": fp_to_delete,
                "site_type": "professional_services",
            }
        )
        c_del, _hd, b_del = _http_call(host, port, "DELETE", f"/v2/evidence/vault?{del_qs}")
        assert c_del == 200
        assert b_del["deleted"] is True
        assert b_del["remaining_count"] == 2
        # Dropping from 3 to 2 items immediately flips L4-904 back to INSUFFICIENT_EVIDENCE
        assert b_del["l4_904_status"] == "INSUFFICIENT_EVIDENCE"
        assert b_del["l6_502_status"] == "BLOCKED"

        # Second delete is cleanly idempotent
        c_del2, _hd2, b_del2 = _http_call(host, port, "DELETE", f"/v2/evidence/vault?{del_qs}")
        assert c_del2 == 200
        assert b_del2["deleted"] is False
        assert b_del2["remaining_count"] == 2
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def test_generate_masterpiece_injects_vault_and_explicit_first_party_evidence(tmp_path: Path) -> None:
    store = LocalStateStore(tmp_path / "state")
    smod = rls.load_local_server_module(store)

    # Seed verified vault items (plus 1 unverified item that must NOT be injected)
    store.save_site_evidence(
        "https://apexcosts.co.uk",
        [
            {
                "type": "credential",
                "statement": "RICS Regulated Practice #081245 since 2014.",
                "source": "https://apexcosts.co.uk/about",
                "verified": True,
                "origin": "interview",
            },
            {
                "type": "measurement",
                "statement": "94% of NEC4 compensation events settled without adjudication across 180 UK projects.",
                "source": "Internal Register 2025",
                "verified": True,
                "origin": "interview",
            },
            {
                "type": "case_study",
                "statement": "Recovered £1.8m on a Midlands rail depot NEC4 contract within 6 weeks.",
                "source": "https://apexcosts.co.uk/case-studies",
                "verified": True,
                "origin": "extracted_verified",
            },
            {
                "type": "testimonial",
                "statement": "Unverified draft review that must NOT leak into generation.",
                "source": "https://apexcosts.co.uk/reviews",
                "verified": False,
                "origin": "extracted",
            },
        ],
    )

    code, resp = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/generate-masterpiece",
        body={
            "keyword": "NEC4 compensation event assessment",
            "content_type": "main_service_page",
            "site_url": "https://apexcosts.co.uk",
            "site_type": "professional_services",
            "use_vault_evidence": True,
            "dry_run": True,
            "save_local": False,
        },
    )
    assert code == 200
    inj = resp["evidence_vault_injection"]
    assert inj["used_vault_evidence"] is True
    assert inj["vault_items_injected"] == 3
    assert inj["total_evidence_items"] == 3
    assert inj["l4_904_status"] == "PASS"
    assert inj["l6_502_status"] == "READY_FOR_HUMAN_REVIEW"

    l1_fpe = resp["pipeline_result"]["fields"]["L1-000"]["first_party_evidence"]
    assert len(l1_fpe) == 3
    assert all("Unverified draft review" not in item["statement"] for item in l1_fpe)

    # Explicit top-level first_party_evidence works even with use_vault_evidence=False
    code_exp, resp_exp = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/generate-masterpiece",
        body={
            "keyword": "API latency observability",
            "content_type": "technical_deep_dive",
            "use_vault_evidence": False,
            "first_party_evidence": [
                {
                    "type": "measurement",
                    "statement": "p99 ingestion latency measured at 18ms across 4.2B daily events.",
                    "source": "MetricPulse Q4 Benchmark",
                }
            ],
            "dry_run": True,
            "save_local": False,
        },
    )
    assert code_exp == 200
    assert resp_exp["evidence_vault_injection"]["used_vault_evidence"] is False
    assert resp_exp["evidence_vault_injection"]["explicit_items_provided"] == 1
    assert len(resp_exp["pipeline_result"]["fields"]["L1-000"]["first_party_evidence"]) == 1

    # use_vault_evidence=True without site_url -> 400
    code_missing, err_missing = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/generate-masterpiece",
        body={
            "keyword": "NEC4 compensation event assessment",
            "use_vault_evidence": True,
            "dry_run": True,
        },
    )
    assert code_missing == 400
    assert "site_url" in err_missing["error"]


def test_validation_method_guards_and_malformed_inputs(tmp_path: Path) -> None:
    store = LocalStateStore(tmp_path / "state")
    smod = rls.load_local_server_module(store)

    # Method guards -> 405
    assert rls.dispatch_local_request(smod, store, "GET", "/v2/evidence/ingest")[0] == 405
    assert rls.dispatch_local_request(smod, store, "GET", "/v2/evidence/interview/submit")[0] == 405
    assert rls.dispatch_local_request(smod, store, "POST", "/v2/evidence/vault", body={})[0] == 405

    # Malformed URLs / path traversal / bad types -> 400
    bad_ingest_payloads = [
        {},
        {"site_url": "http://[::1"},
        {"site_url": "http://example.com:99999"},
        {"site_url": "https://example.com", "local_paths": ["../secret.html"]},
        {"site_url": "https://example.com", "local_paths": ["bad\x00path.html"]},
        {"site_url": "https://example.com", "crawl": "yes"},
        {"site_url": "https://example.com", "max_pages": True},
        {"site_url": "https://example.com", "timeout_seconds": float("nan")},
        {"site_url": "https://example.com", "site_type": "invalid_type"},
        {"site_url": "https://example.com", "keyword": "bad\x00kw"},
    ]
    for payload in bad_ingest_payloads:
        c, r = rls.dispatch_local_request(smod, store, "POST", "/v2/evidence/ingest", body=payload)
        assert c == 400, f"Expected 400 for {payload!r}, got {c}: {r}"
        json.dumps(r, allow_nan=False)

    # Bad submit payloads -> 400
    bad_submit_payloads = [
        {"site_url": "https://example.com"},
        {"site_url": "http://[::1", "qa_pairs": []},
        {"site_url": "https://example.com", "qa_pairs": "not-a-list"},
        {"site_url": "https://example.com", "qa_pairs": [], "verified_extracted": "not-a-list"},
        {"site_url": "https://example.com", "qa_pairs": [], "site_type": "unknown_type"},
    ]
    for payload in bad_submit_payloads:
        c, r = rls.dispatch_local_request(smod, store, "POST", "/v2/evidence/interview/submit", body=payload)
        assert c == 400, f"Expected 400 for {payload!r}, got {c}: {r}"

    # Bad vault GET / DELETE params -> 400
    assert rls.dispatch_local_request(smod, store, "GET", "/v2/evidence/vault?site_url=http://[::1")[0] == 400
    assert rls.dispatch_local_request(smod, store, "GET", "/v2/evidence/vault?site_url=https://a.com&verified_only=maybe")[0] == 400
    assert rls.dispatch_local_request(smod, store, "DELETE", "/v2/evidence/vault?site_url=https://a.com")[0] == 400
    assert rls.dispatch_local_request(smod, store, "DELETE", "/v2/evidence/vault?fingerprint=abc")[0] == 400


class _MockLocalLLMRouter:
    """Offline mock standing in for `local_llm_router.LocalLLMRouter` (zero network calls)."""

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
        return {"content": self._content, "provider": "mock_local", "model": model or "mock-model"}


def test_ingest_use_ai_questions_live_router_and_offline_fallback(tmp_path: Path) -> None:
    store = LocalStateStore(tmp_path / "state")
    smod = rls.load_local_server_module(store)
    drop_dir = _write_sample_site_files(tmp_path)

    # 1. Full AI-authored mode (all missing categories covered by mocked local_llm_router)
    full_ai_payload = json.dumps(
        {
            "questions": [
                {
                    "category": "credential",
                    "question": "Which RICS practice registration date and senior chartership credentials back Apex Costs on NEC4 reviews?",
                    "why_it_matters": "Proves chartered surveyor authority.",
                    "answer_hint": "Include RICS firm number + senior surveyor names.",
                },
                {
                    "category": "case_study",
                    "question": "On the Midlands rail depot NEC4 recovery, what contract option and clause unlocked the £1.8m settlement?",
                    "why_it_matters": "Grounds case study with contractual specificity.",
                },
                {
                    "category": "process",
                    "question": "What exact stages does Apex Costs follow between Early Warning notice and NEC4 compensation event quotation?",
                    "why_it_matters": "Shows proprietary workflow.",
                },
                {
                    "category": "testimonial",
                    "question": "Which Tier-2 civil contractor approved quoting your 4.9/5 rating across 62 NEC4 reviews?",
                    "why_it_matters": "Verifies social proof.",
                },
                {
                    "category": "policy",
                    "question": "What PI insurance limit and conflict-of-interest policy apply to Apex Costs NEC4 advisory mandates?",
                    "why_it_matters": "Confirms commercial compliance.",
                },
                {
                    "category": "measurement",
                    "question": "Over which years was the 94% non-adjudication settlement rate across 180 UK NEC4 projects audited?",
                    "why_it_matters": "Verifies metric timeframe.",
                },
                {
                    "category": "pricing",
                    "question": "What scope is included in Apex Costs fixed-fee NEC4 entitlement reviews versus hourly quantum rates?",
                    "why_it_matters": "Answers commercial fee questions.",
                },
                {
                    "category": "team",
                    "question": "How many years of UK NEC4/JCT contract administration experience does the Apex Costs founding team hold?",
                    "why_it_matters": "Establishes practitioner E-E-A-T.",
                },
            ]
        },
        allow_nan=False,
    )
    full_router = _MockLocalLLMRouter(candidates=["ollama/qwen2.5:7b"], content=full_ai_payload)
    code_ai, resp_ai = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "local_paths": [str(drop_dir)],
            "use_ai_questions": True,
            "llm_model": "ollama/qwen2.5:7b",
        },
        llm_router=full_router,
    )
    assert code_ai == 200
    assert resp_ai["use_ai_questions"] is True
    assert resp_ai["generation_mode"] == "ai"
    assert resp_ai["llm_fallback_reason"] == ""
    assert len(full_router.calls) == 1
    assert full_router.calls[0]["model"] == "ollama/qwen2.5:7b"
    assert all(q["source_mode"] == "ai" for q in resp_ai["questions"])

    # 2. Partial AI response -> ai_with_deterministic_fill
    partial_payload = json.dumps(
        {
            "questions": [
                {
                    "category": "credential",
                    "question": "Confirm Apex Costs RICS Firm #081245 renewal date and scope for NEC4 advisory.",
                    "why_it_matters": "Verifies active RICS status.",
                }
            ]
        },
        allow_nan=False,
    )
    partial_router = _MockLocalLLMRouter(candidates=["deepseek"], content=partial_payload)
    code_part, resp_part = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "local_paths": [str(drop_dir)],
            "use_ai_questions": True,
        },
        llm_router=partial_router,
    )
    assert code_part == 200
    assert resp_part["generation_mode"] == "ai_with_deterministic_fill"
    source_modes = {q["source_mode"] for q in resp_part["questions"]}
    assert source_modes == {"ai", "deterministic"}

    # 3. No local LLM provider configured -> graceful deterministic fallback (zero network!)
    empty_router = _MockLocalLLMRouter(candidates=[])
    code_empty, resp_empty = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "local_paths": [str(drop_dir)],
            "use_ai_questions": True,
        },
        llm_router=empty_router,
    )
    assert code_empty == 200
    assert resp_empty["use_ai_questions"] is True
    assert resp_empty["generation_mode"] == "deterministic"
    assert resp_empty["llm_fallback_reason"] == "no_local_llm_provider_configured"
    assert len(empty_router.calls) == 0
    assert len(resp_empty["questions"]) >= 3
    assert any("Apex Costs" in q["question"] for q in resp_empty["questions"])

    # 4. Router runtime error -> graceful deterministic fallback with error reason recorded
    failing_router = _MockLocalLLMRouter(
        candidates=["ollama/qwen2.5:7b"],
        error=RuntimeError("mocked provider timeout"),
    )
    code_err, resp_err = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "keyword": "NEC4 compensation event assessment",
            "local_paths": [str(drop_dir)],
            "use_ai_questions": True,
        },
        llm_router=failing_router,
    )
    assert code_err == 200
    assert resp_err["generation_mode"] == "deterministic"
    assert "mocked provider timeout" in resp_err["llm_fallback_reason"]
    assert len(resp_err["questions"]) >= 3

    # 5. Invalid use_ai_questions type & prohibited SFT model -> 400
    c_bad_flag, _ = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/ingest",
        body={"site_url": "https://apexcosts.co.uk", "use_ai_questions": "yes"},
    )
    assert c_bad_flag == 400

    c_bad_sft, r_bad_sft = rls.dispatch_local_request(
        smod,
        store,
        "POST",
        "/v2/evidence/ingest",
        body={
            "site_url": "https://apexcosts.co.uk",
            "use_ai_questions": True,
            "llm_model": "legalai-sft-v19.6",
        },
    )
    assert c_bad_sft == 400
    assert "SFT" in r_bad_sft["error"]

