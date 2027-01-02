"""Edge-case tests for search_silo.handoff_export (multi-tenant, offline SQLite Store)."""
from __future__ import annotations

import os as _os

_os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)

import json
from pathlib import Path

import pytest

from search_silo import handoff_export
from search_silo.models import MetricRow, SerpItem, SerpResponse, utcnow
from search_silo.store import Store

try:
    from test_brief_schema import check as check_brief_schema
except ImportError:
    from tests.test_brief_schema import check as check_brief_schema

REPO_ROOT = Path(__file__).resolve().parents[2]
BRIEF_SCHEMA_PATH = REPO_ROOT / "search-silo" / "docs" / "brief.schema.json"
DOMAIN = "tenant-a.example.com"


def _schema() -> dict:
    return json.loads(BRIEF_SCHEMA_PATH.read_text(encoding="utf-8"))


def test_empty_db_and_zero_briefs_multi_tenant(tmp_path: Path) -> None:
    db_path = str(tmp_path / "empty.db")
    store = Store(db_path)
    try:
        # Empty DB
        bundle = handoff_export.build_handoff_bundle(store, DOMAIN)
        assert bundle["site_domain"] == DOMAIN
        assert bundle["counts"]["total_pages"] == 0
        assert bundle["counts"]["valid_pages"] == 0
        assert bundle["counts"]["handoff_problems_count"] == 0
        assert bundle["pages"] == []
        assert bundle["cases"] == {}
        assert bundle["handoff_problems"] == {}
        json.dumps(bundle, allow_nan=False)

        hmap = handoff_export.get_handoff_map(store, DOMAIN)
        assert hmap["counts"]["total_pages"] == 0
        assert hmap["handoff_problems"] == {}
        assert hmap["pages"] == []
        assert handoff_export.get_handoff_page(store, DOMAIN, "missing-page") is None
        assert handoff_export.get_handoff_page(store, DOMAIN, "   ") is None

        # Multi-tenant isolation: tenant-b has a brief, tenant-a still has 0 briefs
        store.save_content_brief(
            "tenant-b.example.com",
            "tenant b service",
            "gb",
            "tenant-b-service",
            {"keyword": "tenant b service", "url_path": "/tenant-b-service"},
            {},
        )
        hmap_a = handoff_export.get_handoff_map(store, DOMAIN)
        assert hmap_a["counts"]["total_pages"] == 0
        assert hmap_a["handoff_problems"] == {}
        assert handoff_export.get_handoff_page(store, DOMAIN, "tenant-b-service") is None
    finally:
        store.close()


def test_missing_site_silo_maps_row_exports_cleanly(tmp_path: Path) -> None:
    store = Store(str(tmp_path / "no_silo_map.db"), site_domain=DOMAIN)
    try:
        assert store.latest_silo_map(DOMAIN) is None
        store.save_content_brief(
            DOMAIN,
            "contract review uk",
            "gb",
            "contract-review-uk",
            {
                "keyword": "contract review uk",
                "url_path": "/services/contract-review",
                "page_role": "commercial_subservice",
                "information_gain_hooks": ["Turnaround times", "Fixed fee scope"],
                "secondary_keywords": ["commercial contract review"],
            },
            {"standard": "geo-2027-v1"},
        )
        bundle = handoff_export.build_handoff_bundle(store, DOMAIN)
        assert bundle["counts"]["total_pages"] == 1
        assert bundle["handoff_problems"] == {}
        case = bundle["cases"]["services-contract-review"]
        assert case["user_input"]["first_party_evidence"] == []
        assert case["user_input"]["site_url"] == f"https://{DOMAIN}/services/contract-review"
        assert handoff_export.check_handoff_case(case) == []
        assert check_brief_schema(_schema(), case["research_brief"], _schema()) == []
        json.dumps(bundle, allow_nan=False)
    finally:
        store.close()


def test_malformed_canonical_and_serp_urls_never_crash_or_emit(tmp_path: Path) -> None:
    store = Store(str(tmp_path / "bad_urls.db"), site_domain=DOMAIN)
    try:
        bad_urls = [
            "http://[invalid/path",
            "javascript:alert(1)",
            "ftp://files.example.com/brief.pdf",
            "data:text/html,<h1>x</h1>",
            "https://:80/missing-host",
        ]
        for idx, bad_url in enumerate(bad_urls):
            kw = f"malformed url case {idx}"
            store.save_serp(
                SerpResponse(
                    "google",
                    "serper",
                    kw,
                    items=[
                        SerpItem(1, "Bad Bracket", "http://[invalid/path"),
                        SerpItem(2, "Bad JS", "javascript:alert(1)"),
                        SerpItem(3, "Bad FTP", "ftp://files.example.com/x"),
                        SerpItem(4, "Placeholder URL", "https://todo.example/guide"),
                        SerpItem(5, "Valid Competitor", "https://rival.example/valid-page"),
                    ],
                ),
                "gb",
                site_domain=DOMAIN,
            )
            store.save_content_brief(
                DOMAIN,
                kw,
                "gb",
                f"malformed-url-case-{idx}",
                {
                    "keyword": kw,
                    "canonical_url": bad_url,
                },
                {},
            )

        # Also test valid url_path fallback when canonical_url is malformed, and stored brief.serp fallback
        store.save_content_brief(
            DOMAIN,
            "fallback path case",
            "gb",
            "fallback-path-case",
            {
                "keyword": "fallback path case",
                "url_path": "/services/clean-path",
                "canonical_url": "javascript:alert(1)",
                "serp": {
                    "engines": {
                        "google": [
                            {"position": 1, "url": "http://[invalid/path", "domain": "[invalid", "title": "Bad"},
                            {"position": 2, "url": "javascript:alert(1)", "domain": "alert", "title": "JS"},
                            {"position": 3, "url": "https://good.example/ok", "domain": "good.example", "title": "Good"},
                        ]
                    }
                },
            },
            {},
        )

        bundle = handoff_export.build_handoff_bundle(store, DOMAIN)
        assert bundle["counts"]["total_pages"] == len(bad_urls) + 1
        assert bundle["handoff_problems"] == {}
        assert "alert-1" not in bundle["cases"]

        for pid, case in bundle["cases"].items():
            assert handoff_export.check_handoff_case(case) == [], pid
            assert check_brief_schema(_schema(), case["research_brief"], _schema()) == [], pid
            if pid == "services-clean-path":
                assert case["user_input"]["site_url"] == f"https://{DOMAIN}/services/clean-path"
            else:
                assert "site_url" not in case["user_input"]

            for rows in case["research_brief"]["serp"]["engines"].values():
                for row in rows:
                    assert row["url"].startswith(("http://", "https://"))
                    assert "[invalid" not in row["url"]
                    assert "todo.example" not in row["url"]
            for comp in case["research_brief"]["competitors"]:
                assert comp["url"].startswith(("http://", "https://"))
                assert "[invalid" not in comp["url"]
        json.dumps(bundle, allow_nan=False)
    finally:
        store.close()


def test_non_finite_floats_in_audits_benchmark_and_brief_json(tmp_path: Path) -> None:
    store = Store(str(tmp_path / "nonfinite.db"), site_domain=DOMAIN)
    try:
        comp_url = "https://rival-nan.example/guide"
        own_url = f"https://{DOMAIN}/services/nan-check"
        store.save_serp(
            SerpResponse(
                "google",
                "serper",
                "nonfinite audit check",
                items=[
                    SerpItem(1, "Rival Competitor", comp_url),
                    SerpItem(2, "Own Page", own_url),
                ],
            ),
            "gb",
            site_domain=DOMAIN,
        )
        # Bypass save_audit's allow_nan=False guard to simulate legacy/corrupt JSON with NaN/Infinity/-Infinity
        bad_comp_json = (
            '{"url": "' + comp_url + '", "domain": "rival-nan.example", "status": "ok", '
            '"word_count": NaN, "h2_count": Infinity, "h3_count": -Infinity, "images": 4, '
            '"internal_links": 10, "external_links": 2, "tables": 0, "lists": 1, "videos": 0, '
            '"has_author": true, "schema_types": ["Article"], "nested": {"bad": NaN, "arr": [1.5, Infinity]}}'
        )
        bad_own_json = (
            '{"url": "' + own_url + '", "domain": "' + DOMAIN + '", "status": "ok", '
            '"word_count": -5, "h2_count": NaN, "h3_count": 2, "images": 1, '
            '"internal_links": 2, "external_links": 0, "tables": 0, "lists": 0, "videos": 0, '
            '"has_author": false, "schema_types": []}'
        )
        now = utcnow()
        store._exec(
            "INSERT INTO page_audits (url, domain, status, status_code, data_json, fetched_at) VALUES (?,?,?,?,?,?)",
            (comp_url, "rival-nan.example", "ok", 200, bad_comp_json, now),
        )
        store._exec(
            "INSERT INTO page_audits (url, domain, status, status_code, data_json, fetched_at) VALUES (?,?,?,?,?,?)",
            (own_url, DOMAIN, "ok", 200, bad_own_json, now),
        )
        # Also inject Infinity into owned_metrics (SQLite stores 1e999 as Inf)
        store._exec(
            "INSERT INTO owned_metrics (source, site, start_date, end_date, query, page, clicks, impressions, ctr, position, pulled_at, site_domain) "
            "VALUES (?,?,?,?,?,?,1e999,1e999,0.0,1e999,?,?)",
            ("gsc", f"sc-domain:{DOMAIN}", "2026-12-01", "2026-12-28", "nonfinite audit check", own_url, now, DOMAIN),
        )
        # Also inject NaN/Infinity into brief_json benchmark/extra fields
        bad_brief_json = (
            '{"keyword": "nonfinite audit check", "url_path": "/services/nan-check", '
            '"benchmark": {"word_count": NaN, "h2_count": Infinity, "h3_count": -Infinity}}'
        )
        store._exec(
            "INSERT INTO site_content_briefs (site_domain, keyword, country, slug, brief_json, geo_2027_json, updated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (DOMAIN, "nonfinite audit check", "gb", "nan-check", bad_brief_json, "{}", now),
        )
        store.db.commit()

        bundle = handoff_export.build_handoff_bundle(store, DOMAIN)
        assert bundle["counts"]["total_pages"] == 1
        assert bundle["handoff_problems"] == {}
        case = bundle["cases"]["services-nan-check"]

        # Strict JSON serialization with allow_nan=False must succeed
        serialized = json.dumps(bundle, allow_nan=False)
        assert "NaN" not in serialized
        assert "Infinity" not in serialized

        comp = case["research_brief"]["competitors"][0]
        assert comp["word_count"] == 0
        assert comp["h2_count"] == 0
        bench = case["research_brief"]["benchmark"]
        assert bench["word_count"] == 0
        assert bench["h2_count"] == 0
        assert bench["h3_count"] == 0
        assert bench["images"] == 4
        assert handoff_export.check_handoff_case(case) == []
        assert check_brief_schema(_schema(), case["research_brief"], _schema()) == []
    finally:
        store.close()


def test_duplicate_keywords_and_slugs_produce_deterministic_unique_page_ids(tmp_path: Path) -> None:
    store = Store(str(tmp_path / "dups.db"), site_domain=DOMAIN)
    try:
        long_path = "/" + ("very-long-service-segment-" * 5) + "end"
        # Duplicate slugs without url_path, duplicate url_path, duplicate long url_path, and multi-country same keyword
        store.save_content_brief(DOMAIN, "alpha slug kw", "gb", "shared-slug", {"keyword": "alpha slug kw"}, {})
        store.save_content_brief(DOMAIN, "beta slug kw", "gb", "shared-slug", {"keyword": "beta slug kw"}, {})
        store.save_content_brief(DOMAIN, "gamma path kw", "gb", "g-1", {"keyword": "gamma path kw", "url_path": "/same-path"}, {})
        store.save_content_brief(DOMAIN, "delta path kw", "gb", "d-1", {"keyword": "delta path kw", "url_path": "/same-path"}, {})
        store.save_content_brief(DOMAIN, "long path kw 1", "gb", "l-1", {"keyword": "long path kw 1", "url_path": long_path}, {})
        store.save_content_brief(DOMAIN, "long path kw 2", "gb", "l-2", {"keyword": "long path kw 2", "url_path": long_path}, {})
        store.save_content_brief(DOMAIN, "shared kw", "gb", "shared-kw", {"keyword": "shared kw", "url_path": "/shared"}, {})
        store.save_content_brief(DOMAIN, "shared kw", "us", "shared-kw", {"keyword": "shared kw", "url_path": "/shared"}, {})

        bundle1 = handoff_export.build_handoff_bundle(store, DOMAIN)
        bundle2 = handoff_export.build_handoff_bundle(store, DOMAIN)

        pids1 = [p["page_id"] for p in bundle1["pages"]]
        pids2 = [p["page_id"] for p in bundle2["pages"]]
        assert len(pids1) == 8
        assert len(pids1) == len(set(pids1))
        assert pids1 == pids2
        assert all(len(pid) <= 80 for pid in pids1)
        assert {"shared-slug", "shared-slug-2", "same-path", "same-path-2", "shared", "shared-2"}.issubset(set(pids1))
        assert bundle1["handoff_problems"] == {}
        json.dumps(bundle1, allow_nan=False)
    finally:
        store.close()


def test_placeholder_tokens_and_script_tags_stripped_without_corrupting_mastodon_or_orthodox(tmp_path: Path) -> None:
    store = Store(str(tmp_path / "sanitize.db"), site_domain=DOMAIN)
    try:
        comp_url = "https://rival.example/mastodon-orthodox"
        store.save_serp(
            SerpResponse(
                "google",
                "serper",
                "mastodon orthodox guide",
                items=[SerpItem(1, "Mastodon & Orthodox TODO", comp_url)],
            ),
            "gb",
            site_domain=DOMAIN,
        )
        store.save_audit(
            {
                "url": comp_url,
                "domain": "rival.example",
                "status": "ok",
                "word_count": 1500,
                "h2_count": 5,
                "has_author": True,
                "schema_types": ["Article", "WebPage TODO"],
                "date_modified": "2026-10-01",
            }
        )
        store.save_content_brief(
            DOMAIN,
            "mastodon orthodox guide",
            "gb",
            "mastodon-orthodox-guide",
            {
                "keyword": "mastodon orthodox guide",
                "url_path": "/guides/mastodon-orthodox",
                "recommended_h1": "TODO",
                "recommended_title": "<script>alert(1)</script> Mastodon & Orthodox Calendar TBD",
                "information_gain_hooks": [
                    "TODO",
                    "TBD",
                    "lorem",
                    "Mastodon federation setup",
                    "Orthodox calendar dates (TBD)",
                    "TODO: Pricing <script>bad()</script>",
                ],
                "competitor_gaps": ["TODO add Mastodon comparison", "Orthodox timeline"],
                "secondary_keywords": ["mastodon server", "TODO", "orthodox traditions"],
                "ai_query_fanout": ["Is Mastodon decentralized?", "How does orthodox dating work TBD"],
                "first_party_evidence": [{"type": "owner_statement", "statement": "Should never be invented"}],
                "waterfall_ready_payload": {
                    "overall_site_description": "TODO",
                    "content_type_profile": "TODO",
                },
            },
            {},
        )

        bundle = handoff_export.build_handoff_bundle(store, DOMAIN)
        assert bundle["handoff_problems"] == {}
        case = bundle["cases"]["guides-mastodon-orthodox"]
        assert case["user_input"]["first_party_evidence"] == []
        raw_brief = case["user_input"]["raw_brief"]
        label = case["_meta"]["label"]

        # Angle brackets & whole-word placeholders removed
        assert "<" not in raw_brief and ">" not in raw_brief
        assert "<" not in label and ">" not in label
        assert "Site: ." not in raw_brief
        assert handoff_export.PLACEHOLDER_RE.search(raw_brief) is None
        assert handoff_export.PLACEHOLDER_RE.search(label) is None

        # Normal words containing 'todo' substrings are preserved intact
        assert "mastodon" in raw_brief.lower()
        assert "orthodox" in raw_brief.lower()
        assert "Mastodon" in label
        assert "Orthodox" in label

        # Placeholder inside schema_types was scrubbed cleanly in benchmark & competitors
        assert "WebPage" in case["research_brief"]["benchmark"]["common_schema_types"]
        assert handoff_export.check_handoff_case(case) == []
        assert check_brief_schema(_schema(), case["research_brief"], _schema()) == []
        json.dumps(bundle, allow_nan=False)
    finally:
        store.close()


def test_country_filtering_gb_vs_us(tmp_path: Path) -> None:
    store = Store(str(tmp_path / "countries.db"), site_domain=DOMAIN)
    try:
        store.save_serp(
            SerpResponse("google", "serper", "solicitor fees", items=[SerpItem(1, "UK Rival", "https://uk-rival.example/fees")]),
            "gb",
            site_domain=DOMAIN,
        )
        store.save_serp(
            SerpResponse("google", "serper", "attorney fees", items=[SerpItem(1, "US Rival", "https://us-rival.example/fees")]),
            "us",
            site_domain=DOMAIN,
        )
        store.save_content_brief(DOMAIN, "solicitor fees", "gb", "solicitor-fees", {"keyword": "solicitor fees", "url_path": "/uk/fees"}, {})
        store.save_content_brief(DOMAIN, "attorney fees", "us", "attorney-fees", {"keyword": "attorney fees", "url_path": "/us/fees"}, {})

        gb_bundle = handoff_export.build_handoff_bundle(store, DOMAIN, country="gb")
        assert gb_bundle["country"] == "gb"
        assert gb_bundle["counts"]["total_pages"] == 1
        assert list(gb_bundle["cases"]) == ["uk-fees"]
        gb_case = gb_bundle["cases"]["uk-fees"]
        assert gb_case["research_brief"]["country"] == "gb"
        assert "Market: United Kingdom, en." in gb_case["user_input"]["raw_brief"]
        assert gb_bundle["handoff_problems"] == {}

        us_bundle = handoff_export.build_handoff_bundle(store, DOMAIN, country="us")
        assert us_bundle["country"] == "us"
        assert us_bundle["counts"]["total_pages"] == 1
        assert list(us_bundle["cases"]) == ["us-fees"]
        us_case = us_bundle["cases"]["us-fees"]
        assert us_case["research_brief"]["country"] == "us"
        assert "Market: United States, en." in us_case["user_input"]["raw_brief"]
        assert us_bundle["handoff_problems"] == {}

        us_map = handoff_export.get_handoff_map(store, DOMAIN, country="us")
        assert [p["page_id"] for p in us_map["pages"]] == ["us-fees"]
        assert handoff_export.get_handoff_page(store, DOMAIN, "uk-fees", country="us") is None
        assert handoff_export.get_handoff_page(store, DOMAIN, "us-fees", country="us") is not None

        fr_bundle = handoff_export.build_handoff_bundle(store, DOMAIN, country="fr")
        assert fr_bundle["counts"]["total_pages"] == 0
        assert fr_bundle["handoff_problems"] == {}
    finally:
        store.close()
