"""Tests for HANDOFF.md ZIP bundle export and GET /silo/site/{own_domain}/handoff-bundle.zip."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)
import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from search_silo import api as api_module
from search_silo import handoff_export, jobs
from search_silo.models import MetricRow, SerpItem, SerpResponse
from search_silo.store import Store

REPO_ROOT = Path(__file__).resolve().parents[2]
COSTS_CONTRACTS_DB_CANDIDATES = (
    REPO_ROOT / ".local_runtime" / "search_silo" / "search_silo.costsandcontracts.co.uk.db",
    REPO_ROOT / "search-silo" / "search_silo.costsandcontracts.co.uk.db",
)

TOKEN = "handoff-zip-test-token-123"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
DOMAIN = "acme.example.com"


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
                    "title": "Loft Conversions Specialist Hub",
                    "slug": "/services/loft-conversions",
                    "canonical_url": f"https://{DOMAIN}/services/loft-conversions",
                    "primary_keyword": "loft conversions uk",
                    "intent": "transactional_pillar",
                    "query_fanout": ["how much does a loft conversion cost"],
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
                        "secondary_keywords": ["rear dormer cost"],
                        "content_spec": {
                            "information_gain_hooks": ["Dormer cost range", "Permitted development rules"],
                        },
                    }
                ],
            }
        ],
        "internal_linking_graph": [
            {"from": "/services/loft-conversions", "to": "/services/loft-conversions/dormer", "rel": "pillar_to_spoke"}
        ],
    }
    store.save_silo_map(DOMAIN, "Acme Lofts", "gb", silo_map)
    store.save_serp(
        SerpResponse(
            "google",
            "serper",
            "loft conversions uk",
            items=[
                SerpItem(1, "Rival One", "https://rival1.example/loft-conversions"),
                SerpItem(2, "Acme Lofts", f"https://{DOMAIN}/services/loft-conversions"),
            ],
            extras={
                "people_also_ask": ["How much does a loft conversion cost?"],
                "related_searches": ["loft conversion prices uk"],
            },
        ),
        "gb",
        site_domain=DOMAIN,
    )
    store.save_audit(
        {
            "url": "https://rival1.example/loft-conversions",
            "domain": "rival1.example",
            "status": "ok",
            "status_code": 200,
            "word_count": 1600,
            "h2_count": 7,
            "has_author": True,
            "schema_types": ["Article"],
            "date_modified": "2026-11-15",
        }
    )
    store.save_audit(
        {
            "url": f"https://{DOMAIN}/services/loft-conversions",
            "domain": DOMAIN,
            "status": "ok",
            "status_code": 200,
            "word_count": 1100,
            "h2_count": 4,
            "has_author": False,
            "schema_types": ["Article"],
            "date_modified": "2026-11-15",
        }
    )
    store.save_owned(
        f"sc-domain:{DOMAIN}",
        "gsc",
        [MetricRow(keys={"query": "loft conversions uk", "page": f"https://{DOMAIN}/services/loft-conversions"}, clicks=10, impressions=150, ctr=0.066, position=2.0)],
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
            "information_gain_hooks": ["Cost breakdown", "Planning rules"],
            "secondary_keywords": ["loft conversion specialist uk"],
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


def _find_costs_contracts_db() -> Path | None:
    for cand in COSTS_CONTRACTS_DB_CANDIDATES:
        if cand.is_file():
            return cand
    return None


class TestHandoffZipBundleApi(unittest.TestCase):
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

    def test_route_requires_auth(self) -> None:
        path = f"/silo/site/{DOMAIN}/handoff-bundle.zip"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(
            self.client.get(path, headers={"Authorization": "Bearer wrong-token"}).status_code,
            401,
        )

    def test_synthetic_store_returns_valid_zip_bundle(self) -> None:
        resp = self.client.get(f"/silo/site/{DOMAIN}/handoff-bundle.zip", headers=AUTH)
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.headers["content-type"], "application/zip")
        self.assertEqual(
            resp.headers["content-disposition"],
            f'attachment; filename="handoff-{DOMAIN}.zip"',
        )
        self.assertEqual(resp.headers["cache-control"], "no-store")
        self.assertEqual(resp.headers["x-handoff-total-pages"], "2")
        self.assertEqual(resp.headers["x-handoff-problems-count"], "0")

        with zipfile.ZipFile(io.BytesIO(resp.content), "r") as zf:
            names = zf.namelist()
            self.assertEqual(names[0], "content_map.json")
            page_files = names[1:]
            self.assertEqual(
                page_files,
                sorted(
                    [
                        "page-services-loft-conversions.json",
                        "page-services-loft-conversions-dormer.json",
                    ]
                ),
            )
            for info in zf.infolist():
                self.assertEqual(info.date_time, (2027, 1, 1, 0, 0, 0))

            cmap = json.loads(zf.read("content_map.json").decode("utf-8"))
            self.assertNotIn("cases", cmap)
            self.assertEqual(cmap["site_domain"], DOMAIN)
            self.assertEqual(cmap["counts"]["total_pages"], 2)
            self.assertEqual(cmap["counts"]["valid_pages"], 2)
            self.assertEqual(cmap["counts"]["handoff_problems_count"], 0)
            self.assertEqual(cmap["handoff_problems"], {})

            for fname in page_files:
                case = json.loads(zf.read(fname).decode("utf-8"))
                self.assertEqual(case["user_input"]["first_party_evidence"], [])
                self.assertEqual(handoff_export.check_handoff_case(case), [])

    def test_safe_zip_filename_validation_rejects_traversal_and_control_chars(self) -> None:
        for bad_name in (
            "",
            "../evil.json",
            "sub/page.json",
            "sub\\page.json",
            "page..json",
            "page\x00.json",
            "page\n.json",
        ):
            with self.subTest(bad_name=bad_name):
                with self.assertRaises(ValueError):
                    handoff_export._validate_safe_zip_filename(bad_name)


class TestHandoffZipBundleRealCostsContractsDb(unittest.TestCase):
    def test_real_costs_contracts_db_zip_contains_282_files_under_10mb_zero_problems(self) -> None:
        db_path = _find_costs_contracts_db()
        if db_path is None:
            self.skipTest("Local Costs & Contracts DB not present")

        store = Store(str(db_path), site_domain="costsandcontracts.co.uk")
        try:
            zip_bytes, meta = handoff_export.build_handoff_zip_bytes(
                store,
                "costsandcontracts.co.uk",
                country="gb",
            )
        finally:
            store.close()

        self.assertLess(len(zip_bytes), 10_000_000)
        self.assertEqual(meta["zip_bytes"], len(zip_bytes))
        self.assertEqual(meta["total_pages"], 281)
        self.assertEqual(meta["valid_pages"], 281)
        self.assertEqual(meta["handoff_problems_count"], 0)
        self.assertEqual(meta["files_count"], 282)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = zf.namelist()
            self.assertEqual(len(names), 282)
            self.assertEqual(names[0], "content_map.json")
            page_names = names[1:]
            self.assertEqual(len(page_names), 281)
            self.assertEqual(page_names, sorted(page_names))
            self.assertTrue(all(n.startswith("page-") and n.endswith(".json") for n in page_names))

            cmap = json.loads(zf.read("content_map.json").decode("utf-8"))
            self.assertNotIn("cases", cmap)
            self.assertEqual(cmap["handoff_problems"], {})
            self.assertEqual(cmap["counts"]["handoff_problems_count"], 0)

            for fname in page_names:
                case = json.loads(zf.read(fname).decode("utf-8"))
                self.assertEqual(case["user_input"]["first_party_evidence"], [])


if __name__ == "__main__":
    unittest.main()
