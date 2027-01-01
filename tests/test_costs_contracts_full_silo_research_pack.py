"""Tests for the compiled Costs & Contracts Full Silo SEO Research Pack (281 pages),
real measured UK competitor SERPs/audits/AI citations, Waterfall CSV batch compatibility,
preloaded batch/brief bridge routes, and Search Silo DB/API preload ingestion.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
SEARCH_SILO_DIR = REPO_ROOT / "search-silo"
WF_SCRIPTS_DIR = REPO_ROOT / "waterfall-content-os" / "waterfall-content-os" / "scripts"
RESEARCH_DIR = REPO_ROOT / "docs" / "costs_contracts_silo_research"
COMBINED_PACK_PATH = RESEARCH_DIR / "combined_silo_research_pack.json"
COMPETITOR_MASTER_PATH = RESEARCH_DIR / "live_competitor_serps_and_audits.json"
ALL_COMP_DIR_PATH = RESEARCH_DIR / "all_competitors_directory.json"
ALL_COMP_CSV_PATH = RESEARCH_DIR / "costs_contracts_all_competitors_matrix.csv"
FULL_KW_JSON_PATH = RESEARCH_DIR / "full_keyword_universe.json"
FULL_KW_CSV_PATH = RESEARCH_DIR / "costs_contracts_full_keyword_universe.csv"
ALL_PAGES_CSV_PATH = RESEARCH_DIR / "waterfall_automation" / "costs_contracts_all_pages_batch.csv"
EXPANSIONS_CSV_PATH = RESEARCH_DIR / "waterfall_automation" / "costs_contracts_80_new_expansions_batch.csv"
BEFORE_AFTER_MD_PATH = REPO_ROOT / "docs" / "COSTS_CONTRACTS_BEFORE_AFTER_AND_COMPETITOR_BENCHMARKS.md"
COMPILER_PATH = REPO_ROOT / "scripts" / "compile_and_ingest_costs_contracts_silo_research.py"

if str(SEARCH_SILO_DIR) not in sys.path:
    sys.path.insert(0, str(SEARCH_SILO_DIR))

from search_silo import api as silo_api  # noqa: E402

TOKEN = "cc-full-silo-test-token"
VALID_PROFILES = {
    "main_service_page",
    "landing_page_sales",
    "informational_blog",
    "technical_deep_dive",
}


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _reject_non_finite(tok: str):
    raise ValueError(f"Non-finite JSON token: {tok}")


class TestCostsContractsFullSiloResearchPack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not COMBINED_PACK_PATH.exists():
            raise unittest.SkipTest(f"Research pack not yet compiled: {COMBINED_PACK_PATH}")
        cls.pack = json.loads(
            COMBINED_PACK_PATH.read_text(encoding="utf-8"),
            parse_constant=_reject_non_finite,
        )
        cls.compiler = _load_module("cc_silo_compiler_test", COMPILER_PATH)
        cls.batch_runner = _load_module(
            "wf_excel_batch_runner_test",
            WF_SCRIPTS_DIR / "excel_batch_runner.py",
        )
        cls.silo_bridge = _load_module(
            "wf_silo_bridge_test",
            WF_SCRIPTS_DIR / "local_search_silo_bridge.py",
        )

    def test_pack_covers_all_silos_expansions_and_unique_keywords(self):
        summary = self.pack["summary"]
        self.assertEqual(summary["shards_count"], 10)
        self.assertEqual(summary["live_dev_pages"], 201)
        self.assertEqual(summary["planned_gap_pages"], 80)
        self.assertEqual(summary["total_pages"], 281)
        self.assertTrue(COMPETITOR_MASTER_PATH.exists())
        self.assertTrue(ALL_COMP_DIR_PATH.exists())
        self.assertTrue(ALL_COMP_CSV_PATH.exists())
        self.assertTrue(FULL_KW_JSON_PATH.exists())
        self.assertTrue(FULL_KW_CSV_PATH.exists())
        self.assertTrue(BEFORE_AFTER_MD_PATH.exists())

        comp_master = json.loads(COMPETITOR_MASTER_PATH.read_text(encoding="utf-8"), parse_constant=_reject_non_finite)
        cs = comp_master["summary"]
        self.assertGreaterEqual(cs["serp_snapshots_total"], 281)
        self.assertEqual(cs["unaudited_competitor_urls"], 0, "Every discovered competitor URL must be attempted")
        self.assertGreaterEqual(cs["unique_competitor_domains_total"], 500)

        kw_uni = json.loads(FULL_KW_JSON_PATH.read_text(encoding="utf-8"), parse_constant=_reject_non_finite)
        kws = kw_uni["summary"]
        self.assertGreaterEqual(kws["total_unique_keywords"], 15000)
        self.assertEqual(kws["pages_covered"], 281)
        self.assertGreaterEqual(kws["min_keywords_per_page"], 35)
        self.assertGreaterEqual(kws["google_uk_autocomplete_added"], 500)
        for row in kw_uni["keywords"]:
            kw_s = row["keyword"]
            self.assertNotIn("api_key", kw_s)
            self.assertNotIn("set-", kw_s)
            self.assertNotIn("_", kw_s)

        for sh in self.pack["shards"]:
            planned = [p for p in sh["pages"] if p["dev_status"] == "planned_gap"]
            self.assertGreaterEqual(len(planned), 6, f"Shard {sh['shard_id']} missing expansions")
            for p in sh["pages"]:
                self.assertIn(p["content_type_profile"], VALID_PROFILES)
                self.assertTrue(p["canonical_url"].startswith("https://www.costsandcontracts.co.uk"))
                wb = p.get("waterfall_brief") or {}
                self.assertGreaterEqual(len(wb.get("first_party_evidence") or []), 3)
                self.assertTrue(p.get("improvement_vs_existing"), f"Missing improvement_vs_existing on {p['url_path']}")

        keywords = [
            p["primary_keyword"].strip().lower()
            for sh in self.pack["shards"]
            for p in sh["pages"]
        ]
        self.assertEqual(len(keywords), 281)
        self.assertEqual(len(set(keywords)), 281, "Duplicate primary_keyword found!")

    def test_waterfall_csv_batches_parse_cleanly(self):
        self.assertTrue(ALL_PAGES_CSV_PATH.exists())
        self.assertTrue(EXPANSIONS_CSV_PATH.exists())
        all_rows = self.batch_runner.parse_uploaded_excel_payload(
            csv_text=ALL_PAGES_CSV_PATH.read_text(encoding="utf-8-sig")
        )
        self.assertEqual(len(all_rows), 281)
        exp_rows = self.batch_runner.parse_uploaded_excel_payload(
            csv_text=EXPANSIONS_CSV_PATH.read_text(encoding="utf-8-sig")
        )
        self.assertEqual(len(exp_rows), 80)
        for row in all_rows:
            self.assertTrue(row.get("keyword"))
            self.assertIn(row.get("content_type"), VALID_PROFILES)
            self.assertIn(
                (row.get("excel_base_brief") or {}).get("content_type_profile"),
                VALID_PROFILES,
            )
            self.assertEqual(
                (row.get("initial_inputs") or {}).get("site_base_url"),
                "https://www.costsandcontracts.co.uk",
            )

    def test_ingest_populates_real_leaderboard_ai_citations_and_preloaded_bridge(self):
        tmp = tempfile.mkdtemp(prefix="cc_silo_ingest_v2_")
        saved_env = {
            k: os.environ.get(k)
            for k in ("SEARCH_SILO_DB", "SEARCH_SILO_API_TOKEN", "SESSION_SECRET_KEY")
        }
        try:
            rt = Path(tmp)
            res = self.compiler.ingest_saved_pack_to_runtime(rt, force=True)
            self.assertEqual(res["status"], "ok")

            os.environ["SEARCH_SILO_DB"] = str(rt / "search_silo" / "search_silo.db")
            os.environ["SEARCH_SILO_API_TOKEN"] = TOKEN
            os.environ["SESSION_SECRET_KEY"] = "test-session-secret"

            client = TestClient(silo_api.app)
            headers = {"X-Silo-Token": TOKEN}

            for dom in ("costsandcontracts.co.uk", silo_api.COSTS_CONTRACTS_DOMAIN):
                r_pack = client.get(f"/silo/site/{dom}/content-pack", headers=headers)
                self.assertEqual(r_pack.status_code, 200, dom)
                body = r_pack.json()
                self.assertIsNotNone(body["silo_map"], dom)
                self.assertGreaterEqual(body["silo_map"]["summary"]["total_keywords_mapped"], 15000, dom)
                self.assertEqual(len(body["content_briefs"]), 281, dom)
                self.assertGreaterEqual(len(body["leaderboard"]), 500, f"Truncated leaderboard for {dom}")
                ai_rep = body.get("ai_citation_report") or {}
                self.assertGreaterEqual(len(ai_rep.get("engines") or {}), 1, f"No AI engines for {dom}")

                r_dev = client.get(f"/silo/site/{dom}/developments", headers=headers)
                self.assertEqual(r_dev.status_code, 200, dom)
                dev = r_dev.json()["developments"]
                self.assertEqual(dev["summary"]["briefs_count"], 281)
                self.assertEqual(dev["summary"]["briefs_with_v4_8"], 281)
                self.assertEqual(dev["summary"]["briefs_with_geo_2027"], 281)
                self.assertEqual(dev["summary"]["leaderboard_domains_count"], len(body["leaderboard"]))
                self.assertEqual(len(dev["leaderboard_summary"]["all_domains"]), len(body["leaderboard"]))
                self.assertGreaterEqual(dev["summary"]["ai_citation_engines_count"], 1)

            # Verify /v2/silo/preloaded-packs bridge endpoint (list, load CSV, reject traversal)
            wf_state = rt / "waterfall_state"
            st_list, listed = self.silo_bridge.dispatch_silo_request(
                "GET", "/v2/silo/preloaded-packs", state_dir=wf_state
            )
            self.assertEqual(st_list, 200)
            self.assertEqual(listed["batch_count"], 13)
            self.assertGreaterEqual(listed["brief_count"], 281)

            st_csv, loaded_csv = self.silo_bridge.dispatch_silo_request(
                "GET",
                "/v2/silo/preloaded-packs?batch=costs_contracts_80_new_expansions_batch.csv",
                state_dir=wf_state,
            )
            self.assertEqual(st_csv, 200)
            self.assertEqual(loaded_csv["row_count"], 80)
            self.assertIn("site_base_url", loaded_csv["csv_text"])

            st_bad, _ = self.silo_bridge.dispatch_silo_request(
                "GET",
                "/v2/silo/preloaded-packs?batch=../secret.csv",
                state_dir=wf_state,
            )
            self.assertEqual(st_bad, 400)
        finally:
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
