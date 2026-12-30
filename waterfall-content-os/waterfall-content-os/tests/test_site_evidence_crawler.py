"""Offline tests for `site_evidence_crawler.py` (TASK-268).

Verifies:
- `ingest_local_site_files`: HTML, Markdown (with YAML frontmatter & JSON-LD), TXT, and
  JSON (single object, list, `{"pages": [...]}` wrapper) ingestion + directory recursion.
- Deterministic `page_role` inference across all 8 roles (`home`, `about`, `service`,
  `case_study`, `pricing`, `reviews`, `contact`, `other`).
- `crawl_site_pages`: polite same-origin crawling with offline injected `fetcher`,
  HTTP 403/401/429 & Cloudflare JS challenge graceful handling (`blocked=True`,
  `blocked_reason`, `fallback_hint`), partial-block resilience, and timeout/error safety.
- SSRF & malformed-URL hardening (`validate_public_crawl_url`, IPv4/IPv6/mapped-IPv6,
  cloud metadata `169.254.169.254`, DNS rebinding to private IP, broken IPv6, bad ports).
- CLI `--local-files --json` strict RFC-8259 output & AST hygiene (stdlib-only, zero
  `datetime.utcnow()`, zero unguarded `urlparse`, 100% `allow_nan=False`).

Zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import socket
import sys
from pathlib import Path
from typing import Any
import urllib.error

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
SCRIPT_PATH = SCRIPTS_DIR / "site_evidence_crawler.py"


def _load_crawler_module():
    spec = importlib.util.spec_from_file_location("site_evidence_crawler_mod", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


crawler = _load_crawler_module()


def _parse_strict_json(raw: str) -> Any:
    def _reject_constant(token: str) -> Any:
        raise ValueError(f"Non-finite JSON constant rejected: {token!r}")

    return json.loads(raw, parse_constant=_reject_constant)


class TestLocalFileDropIngestion:
    def test_ingest_directory_of_html_md_txt_and_json_extracts_all_roles(self, tmp_path: Path) -> None:
        site_dir = tmp_path / "dropped_site"
        site_dir.mkdir()

        # 1. Home HTML with valid JSON-LD, corrupt JSON-LD, script/style noise, and canonical
        (site_dir / "index.html").write_text(
            """<!DOCTYPE html>
            <html>
            <head>
              <title>Acme QS | UK Construction Quantity Surveyors</title>
              <meta name="description" content="RICS-regulated UK quantity surveying and contract adjudication." />
              <link rel="canonical" href="https://acme-qs.example.co.uk/" />
              <style>.hidden { display: none; }</style>
              <script>window.secret = "should_be_ignored";</script>
              <script type="application/ld+json">
                {"@context": "https://schema.org", "@type": "Organization", "name": "Acme QS Ltd"}
              </script>
              <script type="application/ld+json">
                {"broken": NaN}
              </script>
            </head>
            <body>
              <h1>Chartered Quantity Surveyors Across the UK</h1>
              <p>We have resolved over 180 JCT and NEC construction contract disputes since 2016.</p>
              <li>Regulated by RICS under Firm Number 742190.</li>
            </body>
            </html>""",
            encoding="utf-8",
        )

        # 2. About Markdown with YAML frontmatter and JSON-LD fence
        (site_dir / "about-us.md").write_text(
            """---
title: About Acme QS Leadership & Accreditations
description: Meet our Chartered Quantity Surveyors and adjudicators.
url: https://acme-qs.example.co.uk/about
---
# About Acme QS

Our senior directors hold MRICS and FCIArb credentials with 20+ years in UK commercial construction.

## Accreditations
- RICS Regulated Practice since 2016.
- Fellow of the Chartered Institute of Arbitrators (FCIArb).

```json
{"@context": "https://schema.org", "@type": "AboutPage", "name": "About Acme QS"}
```
""",
            encoding="utf-8",
        )

        # 3. Case Studies HTML
        (site_dir / "case-studies.html").write_text(
            """<html><head><title>Construction Case Studies</title></head>
            <body>
              <h1>Recent Adjudication Case Studies</h1>
              <p>Recovered £420,000 in unpaid interim valuations within 28 days for a Manchester subcontractor.</p>
            </body></html>""",
            encoding="utf-8",
        )

        # 4. Pricing TXT
        (site_dir / "pricing.txt").write_text(
            "Fixed-Fee Adjudication Pricing\n\n"
            "Initial contract and dispute review starts at £950 + VAT with 48-hour turnaround.\n\n"
            "Full referral drafting for disputes under £100k is capped at £3,500 + VAT.\n",
            encoding="utf-8",
        )

        # 5. JSON wrapper with reviews, services, contact, and other pages
        (site_dir / "extra_pages.json").write_text(
            json.dumps(
                {
                    "pages": [
                        {
                            "url": "https://acme-qs.example.co.uk/reviews",
                            "title": "Client Reviews & Testimonials",
                            "headings": ["4.9/5 Average Client Rating"],
                            "text_blocks": [
                                "Acme QS secured our retention release in three weeks without court proceedings."
                            ],
                        },
                        {
                            "url": "https://acme-qs.example.co.uk/services/adjudication",
                            "title": "Construction Adjudication Services",
                            "headings": ["28-Day Statutory Adjudication"],
                            "text_blocks": [
                                "End-to-end Notice of Adjudication, Referral Notice, and enforcement support."
                            ],
                        },
                        {
                            "url": "https://acme-qs.example.co.uk/contact",
                            "title": "Contact Our London & Manchester Offices",
                            "text_blocks": ["Call 020 7946 0192 or book a 20-minute initial review."],
                        },
                        {
                            "url": "https://acme-qs.example.co.uk/glossary/pay-less-notice",
                            "title": "Pay Less Notice Glossary Entry",
                            "text_blocks": ["Explainer on Housing Grants Act section 111 timing rules."],
                        },
                    ]
                },
                allow_nan=False,
            ),
            encoding="utf-8",
        )

        res = crawler.ingest_local_site_files(
            [str(site_dir)],
            site_url="https://acme-qs.example.co.uk",
        )
        assert res["schema_version"] == "site_evidence_crawler_v1"
        assert res["mode"] == "local_file_drop"
        assert res["ok"] is True
        assert res["zero_gcp"] is True
        assert res["errors"] == []
        assert res["page_count"] == 8
        assert set(res["roles_discovered"]) == {
            "home",
            "about",
            "service",
            "case_study",
            "pricing",
            "reviews",
            "contact",
            "other",
        }

        home = next(p for p in res["pages"] if p["page_role"] == "home")
        assert home["url"] == "https://acme-qs.example.co.uk/"
        assert "Acme QS" in home["title"]
        assert "RICS-regulated" in home["meta_description"]
        assert len(home["json_ld"]) == 1  # corrupt NaN JSON-LD ignored safely
        assert home["json_ld"][0]["@type"] == "Organization"
        assert all("should_be_ignored" not in blk for blk in home["text_blocks"])

        about = next(p for p in res["pages"] if p["page_role"] == "about")
        assert about["url"] == "https://acme-qs.example.co.uk/about"
        assert len(about["json_ld"]) == 1
        assert any("MRICS" in blk for blk in about["text_blocks"])

        # Strict RFC-8259 JSON round-trip
        encoded = json.dumps(res, allow_nan=False)
        assert _parse_strict_json(encoded)["page_count"] == 8

    def test_ingest_local_files_handles_malformed_paths_and_non_finite_json_cleanly(self, tmp_path: Path) -> None:
        bad_json = tmp_path / "nan_snapshot.json"
        bad_json.write_text('{"title": "Bad", "score": NaN}', encoding="utf-8")

        bad_utf8 = tmp_path / "binary.html"
        bad_utf8.write_bytes(b"\xff\xfe\xfd\x00invalid")

        unsupported = tmp_path / "archive.zip"
        unsupported.write_bytes(b"PK\x03\x04")

        valid_md = tmp_path / "services.md"
        valid_md.write_text("# Contract Services\n\nFixed fee review for UK contractors.\n", encoding="utf-8")

        res = crawler.ingest_local_site_files(
            [
                str(bad_json),
                str(bad_utf8),
                str(unsupported),
                str(tmp_path / "does_not_exist.html"),
                "bad\x00path.html",
                str(valid_md),
            ],
            site_url="https://example.org",
        )
        assert res["ok"] is True  # valid_md succeeded despite sibling errors
        assert res["page_count"] == 1
        assert res["pages"][0]["page_role"] == "service"
        assert len(res["errors"]) >= 5
        assert any("Invalid strict JSON" in e for e in res["errors"])
        assert any("control characters" in e for e in res["errors"])
        assert any("Unsupported file extension" in e for e in res["errors"])
        assert any("Path not found" in e for e in res["errors"])

    def test_ingest_rejects_invalid_site_url_cleanly(self, tmp_path: Path) -> None:
        f = tmp_path / "home.html"
        f.write_text("<html><title>Home</title><body><p>Valid local content here.</p></body></html>", encoding="utf-8")
        res = crawler.ingest_local_site_files([str(f)], site_url="http://[::1")
        assert res["ok"] is False
        assert any("Invalid site_url" in e for e in res["errors"])


class TestResilientSiteCrawler:
    def test_crawl_prioritizes_evidence_pages_and_respects_max_pages(self) -> None:
        pages_map: dict[str, tuple[int, dict[str, str], str]] = {
            "https://acme.example.org/": (
                200,
                {"Content-Type": "text/html; charset=utf-8"},
                """<html><head><title>Acme Home</title></head><body>
                <h1>Acme Engineering</h1>
                <p>ISO 9001 certified industrial heat pump installers in Yorkshire.</p>
                <a href="/about">About Us</a>
                <a href="/services/heat-pumps">Heat Pump Services</a>
                <a href="/case-studies/leeds-factory">Leeds Case Study</a>
                <a href="/pricing">Pricing</a>
                <a href="/reviews">Reviews</a>
                <a href="/contact">Contact</a>
                <a href="/logo.png">Logo</a>
                <a href="https://external-site.example.net/about">External</a>
                </body></html>""",
            ),
            "https://acme.example.org/about": (
                200,
                {"Content-Type": "text/html"},
                "<html><title>About Acme</title><body><h1>About Us</h1><p>MCS accredited since 2018.</p></body></html>",
            ),
            "https://acme.example.org/services/heat-pumps": (
                200,
                {"Content-Type": "text/html"},
                "<html><title>Heat Pump Services</title><body><p>Commercial installations up to 500kW.</p></body></html>",
            ),
            "https://acme.example.org/case-studies/leeds-factory": (
                200,
                {"Content-Type": "text/html"},
                "<html><title>Leeds Case Study</title><body><p>Reduced gas spend by 42% at 3.8 SCOP.</p></body></html>",
            ),
            "https://acme.example.org/pricing": (
                200,
                {"Content-Type": "text/html"},
                "<html><title>Pricing</title><body><p>Feasibility surveys from £750.</p></body></html>",
            ),
        }

        def fake_fetcher(url: str, _timeout: float) -> tuple[int, dict[str, str], str]:
            return pages_map.get(url, (404, {"Content-Type": "text/html"}, "Not Found"))

        res = crawler.crawl_site_pages(
            "https://acme.example.org",
            max_pages=4,
            timeout_seconds=5.0,
            fetcher=fake_fetcher,
        )
        assert res["ok"] is True
        assert res["blocked"] is False
        assert res["blocked_reason"] == ""
        assert res["fallback_hint"] == ""
        assert res["page_count"] == 4
        assert "home" in res["roles_discovered"]
        assert "about" in res["roles_discovered"]
        assert all("external-site.example.net" not in u for u in res["attempted_urls"])
        assert all(not u.endswith(".png") for u in res["attempted_urls"])

    @pytest.mark.parametrize(
        ("status_code", "headers", "body", "expected_substr"),
        [
            (403, {"Server": "cloudflare", "CF-Ray": "8a1b2c3d"}, "Access denied", "403"),
            (401, {"Server": "nginx"}, "Unauthorized", "401"),
            (429, {"Retry-After": "60"}, "Too Many Requests", "429"),
            (
                200,
                {"Server": "cloudflare"},
                "<html><title>Just a moment...</title><body>Checking your browser before accessing</body></html>",
                "WAF/Cloudflare",
            ),
        ],
    )
    def test_crawl_403_and_cloudflare_challenge_return_actionable_fallback_without_crashing(
        self,
        status_code: int,
        headers: dict[str, str],
        body: str,
        expected_substr: str,
    ) -> None:
        calls: list[str] = []

        def blocked_fetcher(url: str, _timeout: float) -> tuple[int, dict[str, str], str]:
            calls.append(url)
            return status_code, headers, body

        res = crawler.crawl_site_pages("https://protected.example.com", max_pages=6, fetcher=blocked_fetcher)
        assert res["ok"] is False
        assert res["blocked"] is True
        assert expected_substr in res["blocked_reason"]
        assert "ingest_local_site_files" in res["fallback_hint"]
        assert res["page_count"] == 0
        # Polite crawler stops immediately when landing page is blocked
        assert len(calls) == 1

    def test_crawl_partial_403_keeps_extracted_pages_and_flags_blocked(self) -> None:
        def partial_fetcher(url: str, _timeout: float) -> tuple[int, dict[str, str], str]:
            if url.rstrip("/") == "https://partial.example.org":
                return (
                    200,
                    {"Content-Type": "text/html"},
                    '<html><title>Home</title><body><p>Welcome to Partial Org.</p><a href="/about">About</a><a href="/pricing">Pricing</a></body></html>',
                )
            if url.endswith("/about"):
                return (
                    200,
                    {"Content-Type": "text/html"},
                    "<html><title>About</title><body><p>Established 2012 in Bristol.</p></body></html>",
                )
            if url.endswith("/pricing"):
                return 403, {"Server": "cloudflare"}, "Blocked"
            return 404, {"Content-Type": "text/html"}, "Not found"

        res = crawler.crawl_site_pages("https://partial.example.org", max_pages=4, fetcher=partial_fetcher)
        assert res["ok"] is True
        assert res["page_count"] == 2
        assert res["blocked"] is True
        assert "403" in res["blocked_reason"]
        assert "ingest_local_site_files" in res["fallback_hint"]

    def test_crawl_handles_timeouts_and_non_finite_parameters_gracefully(self) -> None:
        def timeout_fetcher(_url: str, _timeout: float) -> tuple[int, dict[str, str], str]:
            raise urllib.error.URLError(TimeoutError("timed out"))

        res = crawler.crawl_site_pages(
            "https://slow.example.org",
            max_pages=0,
            timeout_seconds=float("nan"),
            fetcher=timeout_fetcher,
        )
        assert res["ok"] is False
        assert res["blocked"] is True
        assert "timed out" in res["blocked_reason"].lower()
        assert "ingest_local_site_files" in res["fallback_hint"]
        _parse_strict_json(json.dumps(res, allow_nan=False))


class TestSsrfAndUrlHardening:
    @pytest.mark.parametrize(
        "bad_url",
        [
            "",
            "   ",
            "http://[::1",
            "http://example.com:99999/about",
            "http://example.com:abc/about",
            "javascript:alert(1)",
            "file:///etc/passwd",
            "ftp://example.com/file",
            "https://user:pass@example.com/",
            "https://example.com/\x00bad",
            "https://example.com/\r\nInjected: 1",
            "http://localhost:8080/",
            "http://sub.localhost/",
            "http://127.0.0.1/",
            "http://[::1]/",
            "http://[::ffff:127.0.0.1]/",
            "http://10.0.0.5/internal",
            "http://172.16.0.10/admin",
            "http://192.168.1.1/router",
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
            "http://service.internal/api",
            "http://printer.local/",
        ],
    )
    def test_validate_public_crawl_url_blocks_ssrf_and_malformed_urls(self, bad_url: str) -> None:
        ok, norm, err = crawler.validate_public_crawl_url(bad_url, resolve_dns=False)
        assert ok is False, f"Expected {bad_url!r} to be blocked, got norm={norm!r}"
        assert err

    def test_dns_rebinding_to_private_ip_is_blocked(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_getaddrinfo(_host: str, _port: int, **_kw: Any):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 80))]

        monkeypatch.setattr(crawler.socket, "getaddrinfo", fake_getaddrinfo)
        ok, _norm, err = crawler.validate_public_crawl_url("https://rebind.example.com/", resolve_dns=True)
        assert ok is False
        assert "SSRF blocked" in err

        # Live crawl_site_pages with no custom fetcher rejects SSRF target before any HTTP request
        res = crawler.crawl_site_pages("https://rebind.example.com/")
        assert res["ok"] is False
        assert any("SSRF blocked" in e for e in res["errors"])

    def test_public_ip_and_public_dns_allowed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        ok_ip, norm_ip, err_ip = crawler.validate_public_crawl_url("https://93.184.216.34/about", resolve_dns=False)
        assert ok_ip is True and err_ip == ""
        assert norm_ip == "https://93.184.216.34/about"

        def fake_public_dns(_host: str, _port: int, **_kw: Any):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

        monkeypatch.setattr(crawler.socket, "getaddrinfo", fake_public_dns)
        ok_dns, norm_dns, err_dns = crawler.validate_public_crawl_url("https://example.org/", resolve_dns=True)
        assert ok_dns is True and err_dns == ""
        assert norm_dns == "https://example.org/"


class TestCliAndAstHygiene:
    def test_cli_local_files_json_mode_and_missing_args(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        sample = tmp_path / "about.md"
        sample.write_text("# About Us\n\nChartered advisors with 15 years experience.\n", encoding="utf-8")

        rc = crawler.main(["--local-files", str(sample), "--site-url", "https://acme.example.org", "--json"])
        cap = capsys.readouterr()
        assert rc == 0
        payload = _parse_strict_json(cap.out)
        assert payload["ok"] is True
        assert payload["page_count"] == 1
        assert payload["pages"][0]["page_role"] == "about"

        rc_empty = crawler.main([])
        cap_empty = capsys.readouterr()
        assert rc_empty == 2
        assert "error:" in cap_empty.err.lower()

    def test_script_ast_hygiene_stdlib_only_zero_utcnow_guarded_urlparse_strict_json(self) -> None:
        tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"), filename=str(SCRIPT_PATH))
        stdlib = set(sys.stdlib_module_names)

        non_stdlib: list[str] = []
        utcnow_hits: list[int] = []
        unguarded_urlparse: list[int] = []
        non_strict_json: list[int] = []
        strict_json_count = 0

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root not in stdlib:
                        non_stdlib.append(root)
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                if root not in stdlib:
                    non_stdlib.append(root)
            elif isinstance(node, ast.Attribute) and node.attr in ("utcnow", "utcfromtimestamp"):
                utcnow_hits.append(node.lineno)
            elif isinstance(node, ast.Call):
                fn = node.func
                if (
                    isinstance(fn, ast.Attribute)
                    and fn.attr in ("dump", "dumps")
                    and isinstance(fn.value, ast.Name)
                    and fn.value.id == "json"
                ):
                    has_allow_nan_false = any(
                        kw.arg == "allow_nan" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                        for kw in node.keywords
                    )
                    if has_allow_nan_false:
                        strict_json_count += 1
                    else:
                        non_strict_json.append(node.lineno)

        def _walk_urlparse(node: ast.AST, in_try: bool) -> None:
            if isinstance(node, ast.Try):
                for stmt in node.body:
                    _walk_urlparse(stmt, True)
                for h in node.handlers:
                    _walk_urlparse(h, in_try)
                for stmt in node.orelse + node.finalbody:
                    _walk_urlparse(stmt, in_try)
                return
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
                if name in ("urlparse", "urlsplit") and not in_try:
                    unguarded_urlparse.append(node.lineno)
            for child in ast.iter_child_nodes(node):
                _walk_urlparse(child, in_try)

        _walk_urlparse(tree, False)

        assert non_stdlib == []
        assert utcnow_hits == []
        assert unguarded_urlparse == []
        assert non_strict_json == []
        assert strict_json_count >= 1
