"""Tests for HANDOFF.md export & read-only API routes (/handoff-map, /handoff-pages/{page_id})."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from search_silo import api as api_module
from search_silo import handoff_export, jobs
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.store import Store

try:
    from test_brief_schema import check as check_brief_schema
except ImportError:
    from tests.test_brief_schema import check as check_brief_schema

REPO_ROOT = Path(__file__).resolve().parents[2]
BRIEF_SCHEMA_PATH = REPO_ROOT / "search-silo" / "docs" / "brief.schema.json"
MAKE_CASE_PATH = REPO_ROOT / "waterfall-contracts" / "scripts" / "make_case.py"
COSTS_CONTRACTS_DB_CANDIDATES = (
    REPO_ROOT / "search-silo" / "search_silo.costsandcontracts.co.uk.db",
    REPO_ROOT / ".local_runtime" / "search_silo" / "search_silo.costsandcontracts.co.uk.db",
)

TOKEN = "handoff-test-token-123"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
DOMAIN = "acme.example.com"


def _make_audit(url: str, domain: str, *, word_count: int = 1200, h2_count: int = 6, has_author: bool = True) -> dict:
    return {
        "url": url,
        "domain": domain,
        "status": "ok",
        "status_code": 200,
        "word_count": word_count,
        "title_length": 52,
        "meta_description_length": 148,
        "h2_count": h2_count,
        "h3_count": 4,
        "images": 5,
        "images_missing_alt": 0,
        "internal_links": 14,
        "external_links": 4,
        "tables": 1,
        "lists": 3,
        "videos": 0,
        "has_author": has_author,
        "has_open_graph": True,
        "schema_types": ["Article", "Organization"],
        "date_published": "2026-06-01",
        "date_modified": "2026-11-15",
    }


def _seed_synthetic_store(store: Store) -> None:
    silo_map = {
        "schema_version": "silo-map-2027.1",
        "generated_at": "2027-01-01T10:00:00+00:00",
        "site": {
            "brand": "Acme Lofts",
            "own_domain": DOMAIN,
            "country": "gb",
            "language": "en",
            "audience": "UK homeowners booking loft conversions",
        },
        "silos": [
            {
                "id": "silo-1",
                "service": "Loft Conversions",
                "commercial_tier": "Tier 1 — Core Money Silo",
                "pillar": {
                    "title": "Loft Conversions Specialist Hub <UK>",
                    "slug": "/services/loft-conversions",
                    "canonical_url": f"https://{DOMAIN}/services/loft-conversions",
                    "primary_keyword": "loft conversions uk",
                    "intent": "transactional_pillar",
                    "query_fanout": ["how much does a loft conversion cost", "do I need planning permission"],
                },
                "subtopics": [
                    {
                        "id": "silo-1-sub-1",
                        "title": "Dormer Loft Conversion",
                        "slug": "/services/loft-conversions/dormer",
                        "canonical_url": f"https://{DOMAIN}/services/loft-conversions/dormer",
                        "page_role": "commercial_subservice",
                        "page_type": "main_service_page",
                        "intent": "commercial",
                        "primary_keyword": "dormer loft conversion uk",
                        "secondary_keywords": ["rear dormer cost", "dormer loft extension"],
                        "content_spec": {
                            "information_gain_hooks": ["Dormer cost range", "Permitted development rules"],
                        },
                    },
                    {
                        "id": "silo-1-sub-2",
                        "title": "Loft Insulation Guide",
                        "slug": "/guides/loft-insulation",
                        "canonical_url": f"https://{DOMAIN}/guides/loft-insulation",
                        "page_role": "guide",
                        "page_type": "informational_blog",
                        "intent": "informational",
                        "primary_keyword": "loft insulation guide uk",
                        "secondary_keywords": ["pir insulation thickness"],
                        "content_spec": {
                            "information_gain_hooks": ["U-value targets", "Building regulations Part L"],
                        },
                    },
                ],
            }
        ],
        "internal_linking_graph": [
            {"from": "/services/loft-conversions", "to": "/services/loft-conversions/dormer", "rel": "pillar_to_spoke"},
            {"from": "/services/loft-conversions/dormer", "to": "/services/loft-conversions", "rel": "spoke_to_pillar"},
        ],
    }
    store.save_silo_map(DOMAIN, "Acme Lofts", "gb", silo_map)

    # High-priority hub keyword with full SERP, audits, GSC, AI citations, and a placeholder URL filtered out
    store.save_serp(
        SerpResponse(
            "google",
            "serper",
            "loft conversions uk",
            items=[
                SerpItem(1, "Rival One", "https://rival1.example/loft-conversions"),
                SerpItem(2, "Acme Lofts", f"https://{DOMAIN}/services/loft-conversions"),
                SerpItem(3, "Placeholder Page", "https://placeholder.example/lorem-ipsum-demo/"),
            ],
            extras={
                "people_also_ask": ["How much does a loft conversion cost?"],
                "related_searches": ["loft conversion prices uk"],
            },
        ),
        "gb",
        site_domain=DOMAIN,
    )
    store.save_audit(_make_audit("https://rival1.example/loft-conversions", "rival1.example", word_count=1800, h2_count=8))
    store.save_audit(_make_audit(f"https://{DOMAIN}/services/loft-conversions", DOMAIN, word_count=900, h2_count=3, has_author=False))
    store.save_owned(
        f"sc-domain:{DOMAIN}",
        "gsc",
        [MetricRow(keys={"query": "loft conversions uk", "page": f"https://{DOMAIN}/services/loft-conversions"}, clicks=12, impressions=200, ctr=0.06, position=2.0)],
        start="2026-12-01",
        end="2026-12-28",
        site_domain=DOMAIN,
    )
    store.save_owned(
        f"https://{DOMAIN}/",
        "gsc_ai",
        [MetricRow(keys={"query": "loft conversions uk"}, clicks=3, impressions=30, position=2.0)],
        start="2026-12-01",
        end="2026-12-28",
        site_domain=DOMAIN,
    )
    store.save_ai_answer(
        "loft conversions uk",
        "gemini",
        "gemini_grounded",
        "ok",
        "Answer",
        ["https://rival1.example/loft-conversions", f"https://{DOMAIN}/services/loft-conversions"],
        DOMAIN,
        site_domain=DOMAIN,
    )

    # Medium-priority spoke keyword (also test deduplication if duplicate slug/path occurs)
    store.save_serp(
        SerpResponse(
            "brave",
            "brave",
            "dormer loft conversion uk",
            items=[SerpItem(1, "Dormer Rival", "https://rival2.example/dormer")],
        ),
        "gb",
        site_domain=DOMAIN,
    )

    store.save_content_brief(
        DOMAIN,
        "loft conversions uk",
        "gb",
        "loft-conversions-uk",
        {
            "keyword": "loft conversions uk",
            "url_path": "/services/loft-conversions",
            "canonical_url": f"https://{DOMAIN}/services/loft-conversions",
            "page_role": "silo_hub",
            "commercial_tier": "Tier 1 — Core Money Silo",
            "recommended_h1": "Loft Conversions <Specialist> Hub",
            "information_gain_hooks": ["Cost breakdown", "cost breakdown", "Planning rules <2027>"],
            "uk_statutory_and_contract_anchors": ["Part L compliance"],
            "competitor_gaps": ["Detailed fee table"],
            "secondary_keywords": ["loft conversion specialist uk"],
            "ai_query_fanout": ["Do I need building regs for a loft conversion?"],
            "internal_linking": {"sibling_spokes": ["/services/loft-conversions/dormer"]},
            "waterfall_ready_payload": {
                "overall_site_description": "Acme Lofts builds <bespoke> loft conversions in the UK.",
                "content_type_profile": "main_service_page",
            },
        },
        {"standard": "geo-2027-v1"},
    )
    store.save_content_brief(
        DOMAIN,
        "dormer loft conversion uk",
        "gb",
        "dormer-loft-conversion-uk",
        {
            "keyword": "dormer loft conversion uk",
            "url_path": "/services/loft-conversions/dormer",
            "canonical_url": f"https://{DOMAIN}/services/loft-conversions/dormer",
            "page_role": "commercial_subservice",
            "commercial_tier": "Tier 2 — Core Spoke",
        },
        {"standard": "geo-2027-v1"},
    )
    store.save_content_brief(
        DOMAIN,
        "loft insulation guide uk",
        "gb",
        "loft-insulation-guide-uk",
        {
            "keyword": "loft insulation guide uk",
            "url_path": "/guides/loft-insulation",
            "canonical_url": f"https://{DOMAIN}/guides/loft-insulation",
            "page_role": "guide",
            "commercial_tier": "Tier 3 — Supporting",
        },
        {"standard": "geo-2027-v1"},
    )


class TestHandoffExportSyntheticAndApi(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.saved_db = os.environ.get("SEARCH_SILO_DB")
        self.saved_tok = os.environ.get("SEARCH_SILO_API_TOKEN")
        self.base_db = os.path.join(self.tmp, "silo.db")
        os.environ["SEARCH_SILO_DB"] = self.base_db
        os.environ["SEARCH_SILO_API_TOKEN"] = TOKEN

        db_path = jobs.db_path_for(self.base_db, DOMAIN)
        store = Store(db_path, site_domain=DOMAIN)
        try:
            _seed_synthetic_store(store)
        finally:
            store.close()
        self.client = TestClient(api_module.app)

    def tearDown(self) -> None:
        if self.saved_db is None:
            os.environ.pop("SEARCH_SILO_DB", None)
        else:
            os.environ["SEARCH_SILO_DB"] = self.saved_db
        if self.saved_tok is None:
            os.environ.pop("SEARCH_SILO_API_TOKEN", None)
        else:
            os.environ["SEARCH_SILO_API_TOKEN"] = self.saved_tok
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_routes_require_auth(self) -> None:
        for path in (
            f"/silo/site/{DOMAIN}/handoff-map",
            f"/silo/site/{DOMAIN}/handoff-pages/services-loft-conversions",
        ):
            self.assertEqual(self.client.get(path).status_code, 401, path)
            self.assertEqual(
                self.client.get(path, headers={"X-Silo-Token": "wrong"}).status_code,
                401,
                path,
            )

    def test_handoff_map_and_pages_endpoints(self) -> None:
        r_map = self.client.get(f"/silo/site/{DOMAIN}/handoff-map", headers=AUTH)
        self.assertEqual(r_map.status_code, 200, r_map.text)
        data = r_map.json()

        self.assertEqual(data["site_domain"], DOMAIN)
        self.assertEqual(data["handoff_problems"], {})
        self.assertEqual(data["counts"]["total_pages"], 3)
        self.assertEqual(data["counts"]["high"], 1)
        self.assertEqual(data["counts"]["medium"], 1)
        self.assertEqual(data["counts"]["low"], 1)
        self.assertEqual(data["counts"]["handoff_problems_count"], 0)

        pages = data["pages"]
        self.assertEqual([p["priority"] for p in pages], ["high", "medium", "low"])
        self.assertEqual(
            [p["page_id"] for p in pages],
            ["services-loft-conversions", "services-loft-conversions-dormer", "guides-loft-insulation"],
        )

        schema = json.loads(BRIEF_SCHEMA_PATH.read_text(encoding="utf-8"))
        for p in pages:
            r_page = self.client.get(f"/silo/site/{DOMAIN}/handoff-pages/{p['page_id']}", headers=AUTH)
            self.assertEqual(r_page.status_code, 200, r_page.text)
            case = r_page.json()
            self.assertEqual(handoff_export.check_handoff_case(case), [])
            self.assertEqual(case["user_input"]["first_party_evidence"], [])
            self.assertNotIn("<", case["user_input"]["raw_brief"])
            self.assertNotIn(">", case["user_input"]["raw_brief"])
            self.assertEqual(check_brief_schema(schema, case["research_brief"], schema), [])

        # Placeholder SERP URL was excluded from high-priority page
        r_hub = self.client.get(f"/silo/site/{DOMAIN}/handoff-pages/services-loft-conversions", headers=AUTH)
        hub_case = r_hub.json()
        serp_urls = [it["url"] for it in hub_case["research_brief"]["serp"]["engines"]["google"]]
        self.assertNotIn("https://placeholder.example/lorem-ipsum-demo/", serp_urls)
        self.assertEqual(hub_case["research_brief"]["own"]["positions"], {"google": 2})
        self.assertEqual(hub_case["research_brief"]["data_completeness"], {
            "serp": True,
            "competitor_pages": True,
            "owned_metrics": True,
            "ai_citations": True,
        })

        # Unknown page_id returns 404
        r_missing = self.client.get(f"/silo/site/{DOMAIN}/handoff-pages/does-not-exist", headers=AUTH)
        self.assertEqual(r_missing.status_code, 404)

    def test_duplicate_url_paths_deduplicate_cleanly(self) -> None:
        db_path = jobs.db_path_for(self.base_db, DOMAIN)
        store = Store(db_path, site_domain=DOMAIN)
        try:
            store.save_content_brief(
                DOMAIN,
                "dormer loft conversion price",
                "gb",
                "dormer-loft-conversion-price",
                {"keyword": "dormer loft conversion price", "url_path": "/services/loft-conversions/dormer"},
                {},
            )
            bundle = handoff_export.build_handoff_bundle(store, DOMAIN)
            pids = [p["page_id"] for p in bundle["pages"]]
            self.assertEqual(len(pids), len(set(pids)))
            self.assertIn("services-loft-conversions-dormer", pids)
            self.assertIn("services-loft-conversions-dormer-2", pids)
            self.assertEqual(bundle["handoff_problems"], {})
        finally:
            store.close()

    def test_check_handoff_case_flags_contract_violations(self) -> None:
        r_hub = self.client.get(f"/silo/site/{DOMAIN}/handoff-pages/services-loft-conversions", headers=AUTH)
        base = r_hub.json()

        bad_prio = copy.deepcopy(base)
        bad_prio["_meta"]["priority"] = "urgent"
        self.assertTrue(any("priority" in p for p in handoff_export.check_handoff_case(bad_prio)))

        bad_dup_topics = copy.deepcopy(base)
        bad_dup_topics["user_input"]["raw_brief"] = bad_dup_topics["user_input"]["raw_brief"].replace(
            "Part L compliance", "cost breakdown"
        )
        self.assertTrue(any("more than once" in p for p in handoff_export.check_handoff_case(bad_dup_topics)))

        bad_placeholder = copy.deepcopy(base)
        bad_placeholder["_meta"]["label"] = "TODO fix label"
        self.assertTrue(any("TODO" in p for p in handoff_export.check_handoff_case(bad_placeholder)))

        bad_dc = copy.deepcopy(base)
        bad_dc["research_brief"]["data_completeness"]["serp"] = False
        self.assertTrue(any("data_completeness.serp" in p for p in handoff_export.check_handoff_case(bad_dc)))

        bad_ai = copy.deepcopy(base)
        bad_ai["research_brief"]["ai_citations"]["gemini"]["own_cited"] = False
        self.assertTrue(any("own_cited" in p for p in handoff_export.check_handoff_case(bad_ai)))


def _find_costs_contracts_db() -> Path | None:
    for cand in COSTS_CONTRACTS_DB_CANDIDATES:
        if cand.is_file():
            return cand
    return None


class TestHandoffExportRealCostsContractsDb(unittest.TestCase):
    def test_real_costs_contracts_db_exports_281_pages_with_zero_problems_and_make_case_accepts(self) -> None:
        db_path = _find_costs_contracts_db()
        if db_path is None:
            self.skipTest("Local Costs & Contracts DB not present")

        store = Store(str(db_path), site_domain="costsandcontracts.co.uk")
        try:
            bundle = handoff_export.build_handoff_bundle(store, "costsandcontracts.co.uk", country="gb")
        finally:
            store.close()

        self.assertEqual(bundle["counts"]["total_pages"], 281)
        self.assertEqual(bundle["handoff_problems"], {})
        self.assertEqual(bundle["counts"]["handoff_problems_count"], 0)
        self.assertGreater(bundle["counts"]["high"], 0)
        self.assertGreater(bundle["counts"]["medium"], 0)
        self.assertGreater(bundle["counts"]["low"], 0)

        schema = json.loads(BRIEF_SCHEMA_PATH.read_text(encoding="utf-8"))
        for p in bundle["pages"]:
            case = bundle["cases"][p["page_id"]]
            self.assertEqual(case["user_input"]["first_party_evidence"], [])
            self.assertEqual(handoff_export.check_handoff_case(case), [])
            self.assertEqual(check_brief_schema(schema, case["research_brief"], schema), [])

        # Validate sample exported page through waterfall-contracts/scripts/make_case.py (cleaning temp files after)
        sample_id = bundle["pages"][0]["page_id"]
        sample_case = bundle["cases"][sample_id]
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            ui_path = tmp_path / "user_input.json"
            rb_path = tmp_path / "brief.json"
            out_path = tmp_path / f"page-{sample_id}.json"

            ui_path.write_text(json.dumps(sample_case["user_input"], ensure_ascii=False, allow_nan=False), encoding="utf-8")
            rb_path.write_text(json.dumps(sample_case["research_brief"], ensure_ascii=False, allow_nan=False), encoding="utf-8")

            build_proc = subprocess.run(
                [
                    sys.executable,
                    str(MAKE_CASE_PATH),
                    "--user-input",
                    str(ui_path),
                    "--brief",
                    str(rb_path),
                    "--brief-schema",
                    str(BRIEF_SCHEMA_PATH),
                    "--label",
                    sample_case["_meta"]["label"],
                    "--out",
                    str(out_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build_proc.returncode, 0, f"make_case build failed:\n{build_proc.stderr}\n{build_proc.stdout}")

            check_proc = subprocess.run(
                [sys.executable, str(MAKE_CASE_PATH), "--check", str(out_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(check_proc.returncode, 0, f"make_case --check failed:\n{check_proc.stderr}\n{check_proc.stdout}")
            self.assertIn("0 malformed case(s)", check_proc.stdout)


if __name__ == "__main__":
    unittest.main()
