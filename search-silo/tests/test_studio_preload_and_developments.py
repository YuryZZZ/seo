"""Tests for Search Silo Studio preloading, Costs & Contracts developments, and UI wiring."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from search_silo import api as api_module
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store

ROOT = Path(__file__).resolve().parents[1]
STUDIO_HTML_PATH = ROOT / "search_silo" / "web" / "studio.html"
PRESET_DOMAIN = api_module.COSTS_CONTRACTS_DOMAIN
TOKEN = "studio-test-api-token"


class TestDevelopmentsPayloadAndApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "developments_silo.db")
        self.env_keys = [
            "SEARCH_SILO_DB",
            "SEARCH_SILO_API_TOKEN",
            "SESSION_SECRET_KEY",
            "OAUTH_STATE_SIGNING_KEY",
            "ALLOWED_GOOGLE_EMAILS",
            "GOOGLE_CLIENT_ID",
            "GOOGLE_CLIENT_SECRET",
            "PUBLIC_BASE_URL",
            "ALLOWED_PUBLIC_HOSTS",
            "ALLOWED_HOSTS",
            "TRUST_FORWARDED_HOST",
            "TRUST_PROXY_HEADERS",
            "IAP_AUDIENCE",
        ]
        self.saved = {k: os.environ.get(k) for k in self.env_keys}
        for k in self.env_keys:
            os.environ.pop(k, None)
        os.environ["SEARCH_SILO_DB"] = self.db_path
        os.environ["SEARCH_SILO_API_TOKEN"] = TOKEN
        os.environ["SESSION_SECRET_KEY"] = "studio-test-session-secret"
        self.client = TestClient(api_module.app)

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------ pure builder
    def test_build_site_developments_ignores_unrelated_domain(self):
        self.assertIsNone(api_module.build_site_developments("example.com", {}))
        self.assertIsNone(api_module.build_site_developments("", {}))

    def test_build_site_developments_empty_pack_safe(self):
        dev = api_module.build_site_developments(PRESET_DOMAIN, {})
        self.assertIsNotNone(dev)
        assert dev is not None
        self.assertTrue(dev["available"])
        self.assertEqual(dev["site"]["domain"], PRESET_DOMAIN)
        self.assertEqual(dev["summary"]["briefs_count"], 0)
        self.assertEqual(dev["summary"]["leaderboard_domains_count"], 0)
        self.assertEqual(dev["summary"]["ai_citation_engines_count"], 0)
        self.assertEqual(len(dev["roadmap"]), 8)
        self.assertEqual(dev["documented_baseline"]["artifact_count"], 11)

    def test_build_site_developments_structured_summary(self):
        leaderboard = [
            {
                "domain": PRESET_DOMAIN if i == 0 else f"comp{i}.co.uk",
                "is_own": i == 0,
                "keywords_ranked": 10 - i,
                "appearances": 20 - i,
                "top3": 5,
                "avg_position": 4.2,
                "visibility": 0.65,
            }
            for i in range(12)
        ]
        pack = {
            "silo_map": {
                "db_id": 7,
                "summary": {
                    "services_count": 1,
                    "total_pages": 10,
                    "total_keywords_mapped": 50,
                    "live_research_enabled": True,
                },
                "silos": [{"service": "UK Construction Adjudication"}],
            },
            "content_briefs": [
                {
                    "keyword": "construction adjudication costs",
                    "slug": "construction-adjudication-costs",
                    "country": "gb",
                    "updated_at": "2026-03-01T10:00:00Z",
                    "brief": {
                        "schema_version": "4.8",
                        "data_completeness": {
                            "serp": True,
                            "competitor_pages": True,
                            "owned_metrics": True,
                            "ai_citations": True,
                        },
                        "missing_data": ["missing_a", "missing_b"],
                        "serp": {"engines": {"google": {"rank": 1}}},
                        "competitors": [{"domain": "a.co.uk"}, {"domain": "b.co.uk"}],
                        "ai_citations": {"gemini": {"own_cited": True}},
                    },
                    "geo_2027": {
                        "standard": "geo-2027-v1",
                        "query_fanout_lattice": True,
                    },
                },
                {
                    "keyword": "adjudication enforcement",
                    "slug": "adjudication-enforcement",
                    "country": "gb",
                    "updated_at": "2026-03-02T10:00:00Z",
                    "brief": {
                        "schema_version": "4.7",
                        "data_completeness": {
                            "serp": False,
                            "competitor_pages": True,
                            "owned_metrics": False,
                            "ai_citations": False,
                        },
                        "missing_data": ["missing_b", "missing_c"],
                    },
                    "geo_2027": None,
                },
            ],
            "generated_pages": [{"slug": "p1"}],
            "leaderboard": leaderboard,
            "ai_citation_report": {
                "engines": {
                    "gemini": {
                        "queries": 10,
                        "own_cited_in": 4,
                        "most_cited_domains": [
                            {"domain": "competitor.co.uk", "queries_cited_in": 9},
                            {"domain": PRESET_DOMAIN, "queries_cited_in": 4, "is_own": True},
                        ],
                    },
                    "perplexity": {
                        "queries": 10,
                        "own_cited_in": 2,
                        "most_cited_domains": [
                            {"domain": "competitor.co.uk", "queries_cited_in": 8},
                            {"domain": "other.co.uk", "queries_cited_in": 5},
                        ],
                    },
                }
            },
        }

        dev = api_module.build_site_developments(PRESET_DOMAIN.upper(), pack)
        self.assertIsNotNone(dev)
        assert dev is not None
        self.assertTrue(dev["available"])
        self.assertEqual(dev["site"]["brand"], "Costs & Contracts")
        self.assertEqual(dev["site"]["country"], "gb")
        self.assertEqual(dev["site"]["language"], "en")
        self.assertEqual(dev["site"]["service"], "UK Construction Adjudication")

        self.assertEqual(dev["summary"], {
            "briefs_count": 2,
            "briefs_with_v4_8": 1,
            "briefs_with_geo_2027": 1,
            "has_silo_map": True,
            "generated_pages_count": 1,
            "leaderboard_domains_count": 12,
            "ai_citation_engines_count": 2,
        })

        self.assertEqual(dev["silo_map_summary"]["services"], ["UK Construction Adjudication"])
        self.assertEqual(dev["silo_map_summary"]["db_id"], 7)
        self.assertTrue(dev["silo_map_summary"]["live_research_enabled"])

        self.assertEqual(len(dev["briefs_summary"]), 2)
        b0, b1 = dev["briefs_summary"]
        self.assertEqual(b0["brief_schema_version"], "4.8")
        self.assertTrue(b0["has_geo_2027"])
        self.assertEqual(b0["geo_standard"], "geo-2027-v1")
        self.assertEqual(b0["serp_engines"], ["google"])
        self.assertEqual(b0["competitor_count"], 2)
        self.assertEqual(b0["ai_citation_engines"], ["gemini"])
        self.assertFalse(b1["has_geo_2027"])
        self.assertIsNone(b1["geo_standard"])
        self.assertEqual(b1["serp_engines"], [])
        self.assertEqual(b1["ai_citation_engines"], [])

        comp = dev["live_research_completeness"]
        self.assertEqual(comp["total_briefs"], 2)
        self.assertEqual(comp["briefs_with_serp"], 1)
        self.assertEqual(comp["briefs_with_competitor_pages"], 2)
        self.assertEqual(comp["briefs_with_owned_metrics"], 1)
        self.assertEqual(comp["briefs_with_ai_citations"], 1)
        self.assertEqual(comp["missing_data_unique_count"], 3)
        self.assertEqual(comp["missing_data_items"], ["missing_a", "missing_b", "missing_c"])

        lb = dev["leaderboard_summary"]
        self.assertEqual(lb["total_domains"], 12)
        self.assertEqual(len(lb["top_domains"]), 10)
        self.assertTrue(lb["top_domains"][0]["is_own"])
        self.assertEqual(lb["top_domains"][0]["domain"], PRESET_DOMAIN)

        ai = dev["ai_citation_summary"]
        self.assertEqual(ai["engines"], ["gemini", "perplexity"])
        self.assertEqual(ai["total_queries"], 20)
        self.assertEqual(ai["own_cited_in"], 6)
        self.assertEqual(ai["own_citation_share"], 0.3)
        self.assertEqual(ai["top_cited_domains"][0]["domain"], "competitor.co.uk")
        self.assertEqual(ai["top_cited_domains"][0]["queries_cited_in"], 17)
        self.assertTrue(any(d["domain"] == PRESET_DOMAIN and d["is_own"] for d in ai["top_cited_domains"]))

        self.assertEqual(len(dev["roadmap"]), 8)
        self.assertEqual(dev["roadmap"][0]["name"], "canonical_knowledge_graph")
        self.assertEqual(dev["roadmap"][-1]["name"], "production_bundles")

        base = dev["documented_baseline"]
        self.assertEqual(base["artifact_count"], 11)
        self.assertEqual(len(base["documented_outputs"]), 11)
        self.assertEqual(len(base["docs"]), 3)
        self.assertTrue(len(base["scripts"]) >= 6)
        self.assertEqual(base["source"], ["src/full_scale_cost_contracts.py"])
        self.assertIn("docs/COSTS_CONTRACTS_SITE_STRUCTURE.md", base["docs"])
        self.assertIn("scripts/build_full_scale_cost_contracts.py", base["scripts"])
        self.assertTrue(dev["sources_note"])

    # ------------------------------------------------------------ HTTP endpoints
    def test_developments_and_content_pack_require_auth(self):
        headers = {"X-Silo-Token": TOKEN}
        for path in (
            f"/silo/site/{PRESET_DOMAIN}/developments",
            f"/silo/site/{PRESET_DOMAIN}/content-pack",
        ):
            self.assertEqual(self.client.get(path).status_code, 401, path)
            self.assertEqual(
                self.client.get(path, headers={"X-Silo-Token": "wrong-token"}).status_code,
                401,
                path,
            )

        # Bearer and X-Silo-Token both accepted
        r_bearer = self.client.get(
            f"/silo/site/{PRESET_DOMAIN}/developments",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        self.assertEqual(r_bearer.status_code, 200)
        r_header = self.client.get(
            f"/silo/site/{PRESET_DOMAIN}/developments",
            headers=headers,
        )
        self.assertEqual(r_header.status_code, 200)
        self.assertEqual(r_header.json(), r_bearer.json())

        # Without configured API token and no session -> 503 fail-closed
        os.environ.pop("SEARCH_SILO_API_TOKEN", None)
        self.assertEqual(
            self.client.get(f"/silo/site/{PRESET_DOMAIN}/developments").status_code,
            503,
        )

    def test_developments_endpoint_preset_and_other_domain(self):
        headers = {"X-Silo-Token": TOKEN}
        r = self.client.get(f"/silo/site/{PRESET_DOMAIN}/developments", headers=headers)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["site_domain"], PRESET_DOMAIN)
        self.assertTrue(body["available"])
        dev = body["developments"]
        self.assertIsNotNone(dev)
        assert dev is not None
        for key in (
            "available",
            "site",
            "summary",
            "silo_map_summary",
            "briefs_summary",
            "live_research_completeness",
            "leaderboard_summary",
            "ai_citation_summary",
            "roadmap",
            "documented_baseline",
            "sources_note",
        ):
            self.assertIn(key, dev)

        r_other = self.client.get("/silo/site/example.com/developments", headers=headers)
        self.assertEqual(r_other.status_code, 200)
        body_other = r_other.json()
        self.assertEqual(body_other["site_domain"], "example.com")
        self.assertFalse(body_other["available"])
        self.assertIsNone(body_other["developments"])

    def test_content_pack_backward_compatible_with_developments(self):
        headers = {"X-Silo-Token": TOKEN}
        r = self.client.get(f"/silo/site/{PRESET_DOMAIN}/content-pack", headers=headers)
        self.assertEqual(r.status_code, 200)
        pack = r.json()
        for key in (
            "site_domain",
            "silo_map",
            "content_briefs",
            "generated_pages",
            "leaderboard",
            "ai_citation_report",
            "developments",
        ):
            self.assertIn(key, pack)
        self.assertEqual(pack["site_domain"], PRESET_DOMAIN)
        self.assertIsNotNone(pack["developments"])
        self.assertTrue(pack["developments"]["available"])

        r_other = self.client.get("/silo/site/example.com/content-pack", headers=headers)
        self.assertEqual(r_other.status_code, 200)
        pack_other = r_other.json()
        self.assertEqual(pack_other["site_domain"], "example.com")
        self.assertIn("developments", pack_other)
        self.assertIsNone(pack_other["developments"])

    def test_content_pack_and_developments_normalize_country_query(self):
        headers = {"X-Silo-Token": TOKEN}
        store = Store(
            api_module.jobs.db_path_for(self.db_path, PRESET_DOMAIN),
            site_domain=PRESET_DOMAIN,
        )
        try:
            store.save_content_brief(
                PRESET_DOMAIN,
                "roofing",
                "gb",
                "roofing",
                {"schema_version": "4.8"},
                {"schema_version": "geo-2027"},
            )
            store.save_content_brief(
                PRESET_DOMAIN,
                "fences",
                "us",
                "fences",
                {"schema_version": "4.8"},
                {"schema_version": "geo-2027"},
            )
            store.save_serp(
                SerpResponse(
                    engine="google",
                    provider="serper",
                    query="roofing",
                    status="ok",
                    items=[SerpItem(position=1, title="Roof", url="https://example.org/roof")],
                ),
                "gb",
                site_domain=PRESET_DOMAIN,
            )
        finally:
            store.close()

        for params in (None, {"country": ""}, {"country": "   "}):
            r_pack = self.client.get(
                f"/silo/site/{PRESET_DOMAIN}/content-pack",
                headers=headers,
                params=params,
            )
            self.assertEqual(r_pack.status_code, 200, r_pack.text)
            pack = r_pack.json()
            self.assertEqual({b["keyword"] for b in pack["content_briefs"]}, {"roofing", "fences"})
            self.assertEqual(len(pack["leaderboard"]), 1)

            r_dev = self.client.get(
                f"/silo/site/{PRESET_DOMAIN}/developments",
                headers=headers,
                params=params,
            )
            self.assertEqual(r_dev.status_code, 200, r_dev.text)
            summary = r_dev.json()["developments"]["summary"]
            self.assertEqual(summary["briefs_count"], 2)
            self.assertEqual(summary["leaderboard_domains_count"], 1)

        for params in ({"country": "GB"}, {"country": " gb "}):
            r_pack = self.client.get(
                f"/silo/site/{PRESET_DOMAIN}/content-pack",
                headers=headers,
                params=params,
            )
            self.assertEqual(r_pack.status_code, 200, r_pack.text)
            pack = r_pack.json()
            self.assertEqual({b["keyword"] for b in pack["content_briefs"]}, {"roofing"})
            self.assertEqual(len(pack["leaderboard"]), 1)

            r_dev = self.client.get(
                f"/silo/site/{PRESET_DOMAIN}/developments",
                headers=headers,
                params=params,
            )
            self.assertEqual(r_dev.status_code, 200, r_dev.text)
            summary = r_dev.json()["developments"]["summary"]
            self.assertEqual(summary["briefs_count"], 1)
            self.assertEqual(summary["leaderboard_domains_count"], 1)

        r_us = self.client.get(
            f"/silo/site/{PRESET_DOMAIN}/content-pack",
            headers=headers,
            params={"country": "us"},
        )
        self.assertEqual(r_us.status_code, 200, r_us.text)
        self.assertEqual({b["keyword"] for b in r_us.json()["content_briefs"]}, {"fences"})
        self.assertEqual(len(r_us.json()["leaderboard"]), 0)

        r_us_dev = self.client.get(
            f"/silo/site/{PRESET_DOMAIN}/developments",
            headers=headers,
            params={"country": "us"},
        )
        self.assertEqual(r_us_dev.status_code, 200, r_us_dev.text)
        us_summary = r_us_dev.json()["developments"]["summary"]
        self.assertEqual(us_summary["briefs_count"], 1)
        self.assertEqual(us_summary["leaderboard_domains_count"], 0)

    def test_build_site_developments_malformed_pack_resilient(self):
        # None pack
        dev_none = api_module.build_site_developments(PRESET_DOMAIN, None)
        self.assertIsNotNone(dev_none)
        assert dev_none is not None
        self.assertTrue(dev_none["available"])
        self.assertEqual(dev_none["summary"]["briefs_count"], 0)
        self.assertFalse(dev_none["summary"]["has_silo_map"])
        self.assertFalse(dev_none["silo_map_summary"]["available"])
        self.assertEqual(dev_none["summary"]["generated_pages_count"], 0)

        # Malformed nested DB rows mixed with one valid row
        malformed_pack = {
            "silo_map": ["not-a-dict"],
            "content_briefs": [
                123,
                "bad-entry",
                {"keyword": "bad-subfields", "brief": "bad", "geo_2027": "bad"},
                {"keyword": "bad-subfields-2", "brief": ["bad"], "geo_2027": [1, 2]},
                {
                    "keyword": "bad-completeness",
                    "brief": {
                        "schema_version": "4.8",
                        "data_completeness": "bad",
                        "missing_data": 123,
                        "serp": "bad",
                        "competitors": 7,
                        "ai_citations": "bad",
                    },
                    "geo_2027": {"standard": "v2"},
                },
                {
                    "keyword": "valid kw",
                    "slug": "valid-kw",
                    "country": "gb",
                    "updated_at": "2026-12-29T00:00:00Z",
                    "brief": {
                        "schema_version": "4.8",
                        "data_completeness": {"serp": True, "competitor_pages": True},
                        "missing_data": ["gap-1", 2],
                        "serp": {"engines": {"google": {"ok": True}}},
                        "competitors": [{}, {}],
                        "ai_citations": {"chatgpt": {"cited": True}},
                    },
                    "geo_2027": {"standard": "v2"},
                },
            ],
            "generated_pages": 123,
            "leaderboard": [
                123,
                "bad",
                {"domain": "a.com", "is_own": True},
                {"domain": "b.com"},
            ],
            "ai_citation_report": {
                "engines": {
                    "chatgpt": {"queries": "N/A", "own_cited_in": "12.5", "most_cited_domains": 42},
                    "broken": 123,
                    "gemini": {
                        "queries": "10",
                        "own_cited_in": 2,
                        "most_cited_domains": [
                            123,
                            {"domain": PRESET_DOMAIN, "queries_cited_in": {"bad": 1}, "is_own": True},
                        ],
                    },
                    "claude": {
                        "queries": None,
                        "own_cited_in": True,
                        "most_cited_domains": [
                            {"domain": "comp.co.uk", "queries_cited_in": "3.9", "is_own": False}
                        ],
                    },
                }
            },
        }
        dev = api_module.build_site_developments(PRESET_DOMAIN, malformed_pack)
        self.assertIsNotNone(dev)
        assert dev is not None
        self.assertTrue(dev["available"])
        s = dev["summary"]
        self.assertEqual(s["briefs_count"], 4)
        self.assertEqual(s["briefs_with_v4_8"], 2)
        self.assertEqual(s["briefs_with_geo_2027"], 2)
        self.assertFalse(s["has_silo_map"])
        self.assertFalse(dev["silo_map_summary"]["available"])
        self.assertEqual(s["generated_pages_count"], 0)
        self.assertEqual(s["leaderboard_domains_count"], 4)
        self.assertEqual(s["ai_citation_engines_count"], 4)

        lr = dev["live_research_completeness"]
        self.assertEqual(lr["total_briefs"], 4)
        self.assertEqual(lr["briefs_with_serp"], 1)
        self.assertEqual(lr["briefs_with_competitor_pages"], 1)
        self.assertEqual(lr["briefs_with_owned_metrics"], 0)
        self.assertEqual(lr["briefs_with_ai_citations"], 0)
        self.assertEqual(lr["missing_data_unique_count"], 2)
        self.assertEqual(lr["missing_data_items"], ["gap-1", "2"])

        # Every brief summary row has dict data_completeness even for malformed rows
        for row in dev["briefs_summary"]:
            self.assertIsInstance(row["data_completeness"], dict)
        valid_row = dev["briefs_summary"][-1]
        self.assertEqual(valid_row["keyword"], "valid kw")
        self.assertEqual(valid_row["serp_engines"], ["google"])
        self.assertEqual(valid_row["competitor_count"], 2)
        self.assertEqual(valid_row["ai_citation_engines"], ["chatgpt"])

        # Leaderboard skips non-dict entries safely
        self.assertEqual(len(dev["leaderboard_summary"]["top_domains"]), 2)
        self.assertEqual(dev["leaderboard_summary"]["top_domains"][0]["domain"], "a.com")
        self.assertTrue(dev["leaderboard_summary"]["top_domains"][0]["is_own"])

        # AI citations coerce numeric strings / bools / None / dicts safely (bools -> 0 per _safe_int)
        ai = dev["ai_citation_summary"]
        self.assertEqual(ai["engines"], ["broken", "chatgpt", "claude", "gemini"])
        self.assertEqual(ai["total_queries"], 10)
        self.assertEqual(ai["own_cited_in"], 14)
        self.assertEqual(ai["own_citation_share"], 1.4)
        top = {d["domain"]: d for d in ai["top_cited_domains"]}
        self.assertEqual(top["comp.co.uk"]["queries_cited_in"], 3)
        self.assertEqual(top[PRESET_DOMAIN]["queries_cited_in"], 0)
        self.assertTrue(top[PRESET_DOMAIN]["is_own"])

        # Non-dict silo_map with truthy dict, non-list fields everywhere else
        dev2 = api_module.build_site_developments(
            PRESET_DOMAIN,
            {
                "silo_map": {"summary": "bad", "silos": {"not": "list"}},
                "content_briefs": 123,
                "generated_pages": 123,
                "leaderboard": {"bad": 1},
                "ai_citation_report": {"engines": "bad"},
            },
        )
        self.assertIsNotNone(dev2)
        assert dev2 is not None
        self.assertTrue(dev2["summary"]["has_silo_map"])
        self.assertTrue(dev2["silo_map_summary"]["available"])
        self.assertEqual(dev2["silo_map_summary"]["services"], [])
        self.assertIsNone(dev2["silo_map_summary"]["total_pages"])
        self.assertEqual(dev2["summary"]["briefs_count"], 0)
        self.assertEqual(dev2["summary"]["generated_pages_count"], 0)
        self.assertEqual(dev2["summary"]["leaderboard_domains_count"], 0)
        self.assertEqual(dev2["ai_citation_summary"]["engines"], [])
        self.assertIsNone(dev2["ai_citation_summary"]["own_citation_share"])

    def test_developments_and_content_pack_endpoints_tolerate_malformed_data(self):
        class _FakeStore:
            def close(self):
                pass

            def latest_silo_map(self, dom):
                return {"db_id": "s1", "summary": "bad", "silos": {"not": "list"}}

            def list_content_briefs(self, dom, country=None):
                return [
                    123,
                    "bad",
                    {
                        "keyword": "k",
                        "brief": {
                            "schema_version": "4.8",
                            "data_completeness": "bad",
                            "missing_data": 5,
                            "serp": "bad",
                            "competitors": 9,
                        },
                        "geo_2027": ["bad"],
                    },
                ]

            def list_generated_pages(self, dom):
                return 123

        headers = {"X-Silo-Token": TOKEN}
        with (
            patch.object(api_module, "store_for", return_value=_FakeStore()),
            patch.object(
                api_module.competitors,
                "leaderboard",
                return_value=[123, "bad", {"domain": PRESET_DOMAIN, "is_own": True}],
            ),
            patch.object(
                api_module.ai_visibility,
                "citation_report",
                return_value={
                    "engines": {
                        "chatgpt": {
                            "queries": "N/A",
                            "own_cited_in": "2",
                            "most_cited_domains": [
                                {
                                    "domain": PRESET_DOMAIN,
                                    "queries_cited_in": {"bad": 1},
                                    "is_own": True,
                                }
                            ],
                        }
                    }
                },
            ),
        ):
            r_dev = self.client.get(f"/silo/site/{PRESET_DOMAIN}/developments", headers=headers)
            self.assertEqual(r_dev.status_code, 200)
            body = r_dev.json()
            self.assertEqual(body["site_domain"], PRESET_DOMAIN)
            self.assertTrue(body["available"])
            self.assertEqual(body["developments"]["summary"]["briefs_count"], 1)
            self.assertEqual(body["developments"]["summary"]["generated_pages_count"], 0)

            r_pack = self.client.get(f"/silo/site/{PRESET_DOMAIN}/content-pack", headers=headers)
            self.assertEqual(r_pack.status_code, 200)
            pack = r_pack.json()
            self.assertEqual(pack["site_domain"], PRESET_DOMAIN)
            self.assertTrue(pack["developments"]["available"])
            self.assertIsNotNone(pack["silo_map"])

        # Also tolerate non-list provider/store return values in both endpoints
        class _ScalarStore:
            def close(self):
                pass

            def latest_silo_map(self, dom):
                return ["not-a-dict"]

            def list_content_briefs(self, dom, country=None):
                return 123

            def list_generated_pages(self, dom):
                return "bad"

        with (
            patch.object(api_module, "store_for", return_value=_ScalarStore()),
            patch.object(api_module.competitors, "leaderboard", return_value={"bad": 1}),
            patch.object(api_module.ai_visibility, "citation_report", return_value="bad"),
        ):
            r_dev2 = self.client.get(f"/silo/site/{PRESET_DOMAIN}/developments", headers=headers)
            self.assertEqual(r_dev2.status_code, 200)
            self.assertTrue(r_dev2.json()["available"])

            r_pack2 = self.client.get(f"/silo/site/{PRESET_DOMAIN}/content-pack", headers=headers)
            self.assertEqual(r_pack2.status_code, 200)
            pack2 = r_pack2.json()
            self.assertTrue(pack2["developments"]["available"])
            self.assertEqual(pack2["leaderboard"], [])


class TestStudioPreloadAndBriefsUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        cls.scripts = re.findall(r"<script>(.*?)</script>", cls.html, flags=re.DOTALL)
        assert len(cls.scripts) == 1
        cls.script = cls.scripts[0]

    def test_preset_site_and_autoload_wiring(self):
        self.assertIn('domain: "costs-and-contracts-30591337479.europe-west2.run.app"', self.script)
        self.assertIn('brand: "Costs & Contracts"', self.script)
        self.assertIn('country: "gb"', self.script)
        self.assertIn('services: "UK Construction Adjudication"', self.script)

        for fn in ("isPresetDomain", "applyPresetSite", "maybeAutoLoadPreset", "loadSitePack"):
            self.assertIn(f"function {fn}(", self.script)
        self.assertIn("MANUAL_DOMAIN_ENTERED", self.script)
        self.assertIn("AUTO_PRELOAD_ATTEMPTED", self.script)
        self.assertIn("applyPresetSite();", self.script)
        self.assertIn("refreshUiConfig();", self.script)
        # Manual domain input tracked so preset auto-load never overwrites user domain
        self.assertIn('$("domain").addEventListener("input"', self.script)
        self.assertIn("isPresetDomain(cur)", self.script)

    def test_briefs_developments_tab_and_accessible_roles(self):
        self.assertIn('role="tablist"', self.html)
        self.assertIn('role="tabpanel"', self.html)
        tab_match = re.search(
            r'<button[^>]*data-view="briefs"[^>]*>Briefs &amp; Developments</button>',
            self.html,
        )
        self.assertIsNotNone(tab_match, "Briefs & Developments tab missing")
        assert tab_match is not None
        tag = tab_match.group(0)
        self.assertIn('role="tab"', tag)
        self.assertIn('aria-selected="false"', tag)
        self.assertIn('type="button"', tag)
        # Existing views remain present
        for view in ("tree", "keywords", "schema", "pages", "connections", "raw"):
            self.assertIn(f'data-view="{view}"', self.html)

    def test_briefs_leaderboard_citations_and_developments_renderers(self):
        for fn in (
            "resolveSelfcheckKey",
            "renderDevelopmentsPanel",
            "renderLeaderboardAndCitations",
            "renderBriefsSection",
            "renderBriefsView",
        ):
            self.assertIn(f"function {fn}(", self.script)
        for token in (
            "CONTENT_BRIEFS",
            "LEADERBOARD",
            "AI_CITATION_REPORT",
            "DEVELOPMENTS",
            "data_completeness",
            "geo_2027",
            "query_fanout_lattice",
            "passage_extractability",
            "information_gain",
            "ai_mention_vs_citation",
            "core_web_vitals",
            "missing_data",
            "most_cited_domains",
            "own_citation_share",
            "documented_baseline",
            "roadmap",
        ):
            self.assertIn(token, self.script)

    def test_selfcheck_aliases_and_checkkey_badge_mapping(self):
        self.assertIn("const SELFCHECK_KEY_ALIASES = [", self.script)
        for pair in (
            '["fastapi_llm", "fastapi_frontier"]',
            '["gemini", "gemini_grounded"]',
            '["langfuse", "langfuse_tracing"]',
            '["langflow", "langflow_v1_14_1"]',
            '["ddg", "duckduckgo"]',
            '["psi", "pagespeed"]',
            '["kg", "knowledge"]',
            '["opr", "pagerank"]',
            '["gsc", "search_console"]',
            '["bing", "bing"]',
            '["ads_keywords", "google_ads_keyword_planner"]',
            '["dfs_keywords", "dataforseo_keywords"]',
            '["features", "serpapi_features"]',
        ):
            self.assertIn(pair, self.script)

        self.assertIn("const checkKey = resolveSelfcheckKey(p.name);", self.script)
        self.assertNotIn("LAST_SELFCHECK.results[p.name]", self.script)

        # Behavioral check of resolveSelfcheckKey via Node when available
        node_bin = shutil.which("node")
        if not node_bin:
            return
        m_aliases = re.search(r"const SELFCHECK_KEY_ALIASES = \[.*?\];", self.script, flags=re.DOTALL)
        m_fn = re.search(r"function resolveSelfcheckKey\(providerName\)\s*\{.*?\n\}", self.script, flags=re.DOTALL)
        self.assertIsNotNone(m_aliases)
        self.assertIsNotNone(m_fn)
        assert m_aliases is not None and m_fn is not None
        check_js = (
            f"{m_aliases.group(0)}\n"
            "let LAST_SELFCHECK = { results: { fastapi_llm: {}, gemini: {}, langfuse: {}, langflow: {}, ddg: {}, psi: {}, kg: {}, opr: {}, gsc: {}, bing: {}, ads_keywords: {}, dfs_keywords: {}, features: {}, serpapi: {} } };\n"
            f"{m_fn.group(0)}\n"
            "const cases = {\n"
            '  "fastapi_frontier_llm_fleet": "fastapi_llm",\n'
            '  "gemini_grounded": "gemini",\n'
            '  "langfuse_tracing": "langfuse",\n'
            '  "langflow_v1_14_1": "langflow",\n'
            '  "duckduckgo": "ddg",\n'
            '  "pagespeed": "psi",\n'
            '  "knowledge_graph": "kg",\n'
            '  "open_pagerank": "opr",\n'
            '  "search_console": "gsc",\n'
            '  "bing_webmaster": "bing",\n'
            '  "google_ads_keyword_planner": "ads_keywords",\n'
            '  "dataforseo_keywords": "dfs_keywords",\n'
            '  "serpapi_features": "features",\n'
            '  "serpapi": "serpapi",\n'
            '  "unknown_provider": ""\n'
            "};\n"
            "for (const [k, v] of Object.entries(cases)) {\n"
            "  const got = resolveSelfcheckKey(k);\n"
            "  if (got !== v) { console.error('mismatch', k, got, v); process.exit(1); }\n"
            "}\n"
            "console.log('ok');\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            js_path = os.path.join(tmp, "checkkey.js")
            with open(js_path, "w", encoding="utf-8") as fh:
                fh.write(check_js)
            res = subprocess.run([node_bin, js_path], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, res.stderr or res.stdout)
            self.assertEqual(res.stdout.strip(), "ok")

    def test_xss_escaping_and_token_storage_invariants(self):
        # No token stored in localStorage, no inline event handlers
        self.assertNotIn("localStorage.setItem", self.html)
        self.assertNotIn("localStorage.getItem", self.html)
        self.assertEqual(re.findall(r"\bon[a-z]+\s*=", self.html, flags=re.IGNORECASE), [])
        # All dynamic rendering uses XSS-safe DOM APIs (zero innerHTML / outerHTML / insertAdjacentHTML)
        self.assertNotIn("innerHTML", self.script)
        self.assertNotIn("outerHTML", self.script)
        self.assertNotIn("insertAdjacentHTML", self.script)
        self.assertIn("document.createElement", self.script)
        self.assertIn("document.createTextNode", self.script)
        self.assertIn("replaceChildren", self.script)
        # Chat log appends via textContent (never innerHTML)
        m_add = re.search(r"function addMsg\([^)]*\)\s*\{(.*?)\n\}", self.script, flags=re.DOTALL)
        self.assertIsNotNone(m_add)
        assert m_add is not None
        self.assertIn("textContent", m_add.group(1))
        self.assertNotIn("innerHTML", m_add.group(1))


if __name__ == "__main__":
    unittest.main()
