"""Malformed-URL hardening unit + route tests for the 5 root URL-heavy core engines (TASK-205).

Covers:
1. `src/api/redirect_engine.py` (`/api/v1/redirects/{trace,audit-batch,generate-rules}`)
2. `src/api/canonical_engine.py` (`/api/v1/canonical/{canonicalize,audit-cluster}`)
3. `src/api/sitemap_engine.py` (`/api/v1/sitemap/{parse,generate}`)
4. `src/api/hreflang_engine.py` (`/api/v1/hreflang/{audit,generate}`)
5. `src/api/indexnow_engine.py` (`/api/v1/indexnow/{submit,generate-key}`)

Verifies that malformed IPv6 URLs (`http://[::1`), out-of-range/non-numeric ports
(`http://example.com:99999`), control characters (`\x00`, `\r\n`, `\x7f`), and non-string
inputs produce clean structured findings or clean `ValueError` -> HTTP 400/422 instead
of unhandled HTTP 500 crashes. Strictly offline / zero GCP / zero network.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.api.canonical_engine import CanonicalEngine
from src.api.hreflang_engine import HreflangEngine
from src.api.indexnow_engine import IndexNowEngine
from src.api.main import app
from src.api.redirect_engine import RedirectEngine
from src.api.schemas import (
    HreflangAuditRequest,
    HreflangClusterItem,
    HreflangGenerateRequest,
    HreflangIssueCategory,
    HreflangTag,
    RedirectPair,
    RedirectRuleGenerateRequest,
    ServerRuleFormat,
    SitemapAuditGenerateRequest,
    SitemapAuditUrlEntry,
    SitemapIndexEntry,
    SitemapParseRequest,
)
from src.api.sitemap_engine import SitemapEngine

client = TestClient(app)

MALFORMED_URLS = [
    "http://[::1",
    "https://[invalid]/page",
    "http://example.com:99999/path",
    "https://example.com:notaport/path",
    "https://example.com/ok\x00evil",
    "https://example.com/ok\r\nX-Injected: 1",
    "https://example.com/ok\x7f",
]


# ==============================================================================
# 0. Structural Guard: Every urlparse/urlsplit call in all 5 engines is inside try:
# ==============================================================================


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/api/redirect_engine.py",
        "src/api/canonical_engine.py",
        "src/api/sitemap_engine.py",
        "src/api/hreflang_engine.py",
        "src/api/indexnow_engine.py",
    ],
)
def test_all_url_parse_calls_are_guarded_by_try_block(rel_path: str) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    source = (repo_root / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel_path)

    unguarded: list[int] = []

    def _walk(node: ast.AST, in_try: bool) -> None:
        if isinstance(node, ast.Try):
            for child in node.body:
                _walk(child, True)
            for handler in node.handlers:
                _walk(handler, in_try)
            for child in node.orelse + node.finalbody:
                _walk(child, in_try)
            return

        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
            if name in ("urlparse", "urlsplit") and not in_try:
                unguarded.append(node.lineno)

        for child in ast.iter_child_nodes(node):
            _walk(child, in_try)

    _walk(tree, False)
    assert unguarded == [], f"Unguarded urlparse/urlsplit call(s) in {rel_path} at line(s): {unguarded}"


# ==============================================================================
# 1. RedirectEngine Unit + Route Hardening
# ==============================================================================


class TestRedirectEngineMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_normalize_url_rejects_malformed_urls(self, bad_url: str) -> None:
        with pytest.raises(ValueError):
            RedirectEngine.normalize_url(bad_url)

    @pytest.mark.parametrize("bad_val", [123, ["http://example.com"], {"url": "x"}])
    def test_normalize_url_rejects_non_strings(self, bad_val: Any) -> None:
        with pytest.raises(ValueError):
            RedirectEngine.normalize_url(bad_val)

    @pytest.mark.parametrize("fmt", list(ServerRuleFormat))
    @pytest.mark.parametrize("bad_url", ["http://[::1", "http://example.com:99999/old", "/old\r\nrewrite /evil"])
    def test_generate_server_rules_rejects_malformed_urls(self, fmt: ServerRuleFormat, bad_url: str) -> None:
        req = RedirectRuleGenerateRequest(
            format=fmt,
            status_code=301,
            redirect_pairs=[RedirectPair(source=bad_url, target="https://example.com/new")],
        )
        with pytest.raises(ValueError):
            RedirectEngine.generate_server_rules(req)

    @pytest.mark.parametrize("bad_url", ["http://[::1", "http://example.com:99999/a", "https://example.com/\x00"])
    def test_redirect_routes_return_400_never_500(self, bad_url: str) -> None:
        r_trace = client.post("/api/v1/redirects/trace", json={"initial_url": bad_url, "hops": []})
        assert r_trace.status_code == 400

        r_batch = client.post(
            "/api/v1/redirects/audit-batch",
            json={"traces": [{"initial_url": bad_url, "hops": []}]},
        )
        assert r_batch.status_code == 400

        r_rules = client.post(
            "/api/v1/redirects/generate-rules",
            json={
                "format": "nginx",
                "status_code": 301,
                "redirect_pairs": [{"source": bad_url, "target": "https://example.com/new"}],
            },
        )
        assert r_rules.status_code == 400


# ==============================================================================
# 2. CanonicalEngine Unit + Route Hardening
# ==============================================================================


class TestCanonicalEngineMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_normalize_and_canonicalize_reject_malformed_urls(self, bad_url: str) -> None:
        with pytest.raises(ValueError):
            CanonicalEngine.normalize_url(bad_url)
        with pytest.raises(ValueError):
            CanonicalEngine.canonicalize_url(bad_url)

    @pytest.mark.parametrize("bad_val", [None, 123, ["https://example.com"], {}])
    def test_canonicalize_and_cluster_reject_non_strings(self, bad_val: Any) -> None:
        with pytest.raises(ValueError):
            CanonicalEngine.canonicalize_url(bad_val)
        if bad_val is not None:
            with pytest.raises(ValueError):
                CanonicalEngine.audit_faceted_cluster([bad_val])

    @pytest.mark.parametrize("bad_url", ["http://[::1", "http://example.com:99999/shop?utm_source=x", "https://example.com/\x00"])
    def test_canonical_routes_return_400_never_500(self, bad_url: str) -> None:
        r_single = client.post("/api/v1/canonical/canonicalize", json={"url": bad_url})
        assert r_single.status_code == 400

        r_cluster = client.post("/api/v1/canonical/audit-cluster", json={"urls": [bad_url]})
        assert r_cluster.status_code == 400


# ==============================================================================
# 3. SitemapEngine Unit + Route Hardening
# ==============================================================================


class TestSitemapEngineMalformedUrls:
    @pytest.mark.parametrize("bad_url", ["http://[::1", "http://example.com:99999/page", "https://example.com:abc/p"])
    def test_parse_sitemap_urlset_and_index_flag_malformed_urls_as_structured_issues(self, bad_url: str) -> None:
        engine = SitemapEngine()

        xml_urlset = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"<url><loc>{bad_url}</loc></url>"
            "</urlset>"
        )
        res_u = engine.parse_sitemap(SitemapParseRequest(xml_content=xml_urlset))
        assert res_u.is_valid_xml is True
        assert len(res_u.urls) == 1
        assert res_u.urls[0].issues, f"Expected structured issue for malformed <loc> {bad_url!r}"

        xml_index = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"<sitemap><loc>{bad_url}</loc></sitemap>"
            "</sitemapindex>"
        )
        res_i = engine.parse_sitemap(SitemapParseRequest(xml_content=xml_index))
        assert res_i.is_valid_xml is True
        assert len(res_i.sitemaps) == 1
        assert res_i.sitemaps[0].issues, f"Expected structured issue for malformed sub-sitemap <loc> {bad_url!r}"

    @pytest.mark.parametrize("bad_url", MALFORMED_URLS)
    def test_generate_sitemap_rejects_malformed_urls(self, bad_url: str) -> None:
        engine = SitemapEngine()
        with pytest.raises(ValueError):
            engine.generate_sitemap(
                SitemapAuditGenerateRequest(is_index=False, urls=[SitemapAuditUrlEntry(loc=bad_url)])
            )
        with pytest.raises(ValueError):
            engine.generate_sitemap(
                SitemapAuditGenerateRequest(is_index=True, sitemaps=[SitemapIndexEntry(loc=bad_url)])
            )

    @pytest.mark.parametrize("bad_url", ["http://[::1", "http://example.com:99999/a", "https://example.com/\x00"])
    def test_sitemap_routes_handle_malformed_urls_without_500(self, bad_url: str) -> None:
        r_gen_u = client.post(
            "/api/v1/sitemap/generate",
            json={"is_index": False, "urls": [{"loc": bad_url}]},
        )
        assert r_gen_u.status_code == 400

        r_gen_i = client.post(
            "/api/v1/sitemap/generate",
            json={"is_index": True, "sitemaps": [{"loc": bad_url}]},
        )
        assert r_gen_i.status_code == 400

        if "\x00" not in bad_url:
            xml = f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{bad_url}</loc></url></urlset>'
            r_parse = client.post("/api/v1/sitemap/parse", json={"xml_content": xml})
            assert r_parse.status_code == 200
            assert r_parse.json()["urls"][0]["issues"]


# ==============================================================================
# 4. HreflangEngine Unit + Route Hardening
# ==============================================================================


class TestHreflangEngineMalformedUrls:
    @pytest.mark.parametrize("bad_url", MALFORMED_URLS + [None, 123, ["x"]])  # type: ignore[list-item]
    def test_is_absolute_and_normalize_never_crash(self, bad_url: Any) -> None:
        assert HreflangEngine.is_absolute_url(bad_url) is False
        norm = HreflangEngine.normalize_url(bad_url)
        assert isinstance(norm, str)

    @pytest.mark.parametrize("bad_url", ["http://[::1", "http://example.com:99999/en", "https://example.com/\x00"])
    def test_audit_cluster_returns_structured_critical_issue_never_crashes(self, bad_url: str) -> None:
        req = HreflangAuditRequest(
            cluster=[
                HreflangClusterItem(
                    url=bad_url,
                    tags=[HreflangTag(lang_code="en-US", url=bad_url)],
                )
            ],
            check_x_default=False,
        )
        resp = HreflangEngine.audit_cluster(req)
        assert resp.is_valid is False
        assert any(i.category == HreflangIssueCategory.RELATIVE_URL for i in resp.issues)

        r_audit = client.post(
            "/api/v1/hreflang/audit",
            json={
                "cluster": [{"url": bad_url, "tags": [{"lang_code": "en-US", "url": bad_url}]}],
                "check_x_default": False,
            },
        )
        assert r_audit.status_code == 200
        assert r_audit.json()["is_valid"] is False

    @pytest.mark.parametrize("bad_url", ["http://[::1", "http://example.com:99999/en", "https://example.com/\x00"])
    def test_generate_tags_route_returns_400_on_malformed_urls(self, bad_url: str) -> None:
        with pytest.raises(ValueError):
            HreflangEngine.generate_tags(HreflangGenerateRequest(url_map={"en-US": bad_url}))

        r_gen = client.post("/api/v1/hreflang/generate", json={"url_map": {"en-US": bad_url}})
        assert r_gen.status_code == 400


# ==============================================================================
# 5. IndexNowEngine Unit + Route Hardening
# ==============================================================================


class TestIndexNowEngineMalformedUrls:
    @pytest.mark.parametrize("bad_val", MALFORMED_URLS + [None, 123, ["example.com"]])  # type: ignore[list-item]
    def test_normalize_host_and_validate_url_never_crash(self, bad_val: Any) -> None:
        assert isinstance(IndexNowEngine.normalize_host(bad_val), str)
        assert IndexNowEngine.validate_host(bad_val) is False
        assert IndexNowEngine.validate_url_against_host(bad_val, "example.com") is False
        assert IndexNowEngine.validate_url_against_host("https://example.com/a", bad_val) is False

    def test_validate_urls_handles_mixed_malformed_and_non_strings(self) -> None:
        valid, invalid = IndexNowEngine.validate_urls(
            "example.com",
            [
                "https://example.com/good",
                "http://[::1",
                "http://example.com:99999/bad-port",
                "https://example.com/ctrl\x00",
                123,  # type: ignore[list-item]
                None,  # type: ignore[list-item]
            ],
        )
        assert valid == ["https://example.com/good"]
        assert len(invalid) == 4

    @pytest.mark.parametrize("bad_url", ["http://[::1", "http://example.com:99999/p", "https://example.com/\x00"])
    def test_indexnow_routes_return_400_never_500(self, bad_url: str) -> None:
        r_key = client.post("/api/v1/indexnow/generate-key", json={"host": bad_url})
        assert r_key.status_code == 400

        r_sub_bad_host = client.post(
            "/api/v1/indexnow/submit",
            json={
                "host": bad_url,
                "key": "abcdef1234567890",
                "url_list": ["https://example.com/page"],
                "dry_run": True,
            },
        )
        assert r_sub_bad_host.status_code == 400

        r_sub_bad_url = client.post(
            "/api/v1/indexnow/submit",
            json={
                "host": "example.com",
                "key": "abcdef1234567890",
                "url_list": [bad_url],
                "dry_run": True,
            },
        )
        assert r_sub_bad_url.status_code == 400
