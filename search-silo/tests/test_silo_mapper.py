"""Tests for reusable Silo Map Schema builder, WebUI Studio, and Langflow v1.12 integration."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from search_silo import api, langfuse_tracer, silo_mapper


class SiloMapperAndStudioTests(unittest.TestCase):
    def test_build_silo_map_universal_reusable_schema(self) -> None:
        res = silo_mapper.build_silo_map(
            services=["Construction Adjudication", "JCT Contract Review"],
            own_domain="example.co.uk",
            brand_name="Example Law",
            country="gb",
            live_research=False,
        )
        self.assertEqual(res["schema_version"], "silo-map-2027.1")
        self.assertEqual(res["summary"]["services_count"], 2)
        self.assertEqual(res["summary"]["total_pages"], 12)  # 2 pillars + 10 spokes
        self.assertEqual(len(res["silos"]), 2)
        first = res["silos"][0]
        self.assertEqual(first["pillar"]["slug"], "/services/construction-adjudication/")
        self.assertEqual(len(first["subtopics"]), 5)
        self.assertIn("organization", first["jsonld_templates"])
        self.assertIn("service_pillar", first["jsonld_templates"])
        self.assertIn("author_profile", first["jsonld_templates"])
        self.assertGreater(len(res["internal_linking_graph"]), 10)
        self.assertEqual(res["technical_2027_requirements"]["core_web_vitals"]["INP_ms"], "<= 200")

    def test_api_studio_ui_and_silo_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "silo.db")
            with patch.dict(os.environ, {
                "SEARCH_SILO_API_TOKEN": "test-tok",
                "LANGFLOW_URL": "https://langflow.example",
                "SEARCH_SILO_DB": db_path,
            }):
                client = TestClient(api.app)
                r_ui = client.get("/")
                self.assertEqual(r_ui.status_code, 200)
                self.assertIn("Search Silo Studio", r_ui.text)
                self.assertEqual(r_ui.headers.get("cache-control"), "no-store")

                r_cfg = client.get("/ui/config")
                self.assertEqual(r_cfg.status_code, 200)
                self.assertEqual(r_cfg.json()["langflow_url"], "https://langflow.example")

                r_map = client.post(
                    "/silo/map",
                    headers={"Authorization": "Bearer test-tok"},
                    json={"services": ["Dental Implants"], "own_domain": "smileclinic.co.uk", "brand_name": "Smile Clinic", "country": "gb"},
                )
                self.assertEqual(r_map.status_code, 200)
                body = r_map.json()
                self.assertEqual(body["summary"]["services_count"], 1)
                self.assertEqual(body["silos"][0]["service"], "Dental Implants")
                self.assertIsNotNone(body["db_id"])

                # Verify persisted in site_silo_maps and served by /silo/site/{domain}/content-pack
                r_pack = client.get(
                    "/silo/site/smileclinic.co.uk/content-pack",
                    headers={"Authorization": "Bearer test-tok"},
                )
                self.assertEqual(r_pack.status_code, 200)
                pack = r_pack.json()
                self.assertEqual(pack["site_domain"], "smileclinic.co.uk")
                self.assertEqual(pack["silo_map"]["db_id"], body["db_id"])

                # Blank and padded own_domain values are normalized before building/persisting
                r_blank = client.post(
                    "/silo/map",
                    headers={"Authorization": "Bearer test-tok"},
                    json={"services": ["Dental Implants"], "own_domain": "   ", "brand_name": "Blank Domain", "country": "gb"},
                )
                self.assertEqual(r_blank.status_code, 200, r_blank.text)
                self.assertIsNotNone(r_blank.json()["db_id"])

                r_padded = client.post(
                    "/silo/map",
                    headers={"Authorization": "Bearer test-tok"},
                    json={"services": ["Dental Implants"], "own_domain": "  padded.example  ", "brand_name": "Padded Domain", "country": "gb"},
                )
                self.assertEqual(r_padded.status_code, 200, r_padded.text)
                self.assertIsNotNone(r_padded.json()["db_id"])

                vault = api._vault_store()
                try:
                    vault_domains = [r["site_domain"] for r in vault.db.execute("SELECT site_domain FROM site_silo_maps ORDER BY id")]
                finally:
                    vault.close()
                self.assertIn("default", vault_domains)
                self.assertFalse(any(d != d.strip() for d in vault_domains))

                padded_store = api.store_for("padded.example")
                try:
                    padded_domains = [r["site_domain"] for r in padded_store.db.execute("SELECT site_domain FROM site_silo_maps ORDER BY id")]
                finally:
                    padded_store.close()
                self.assertEqual(padded_domains, ["padded.example"])

                with patch.object(
                    silo_mapper, "trigger_langflow",
                    return_value={"outputs": [{"outputs": [{"results": {"message": {"text": "Flow ran ok"}}}]}]},
                ):
                    r_chat = client.post(
                        "/silo/chat",
                        headers={"Authorization": "Bearer test-tok"},
                        json={"message": "Build silo", "flow_id": "flow-123"},
                    )
                self.assertEqual(r_chat.status_code, 200)
                self.assertEqual(r_chat.json()["backend"], "langflow")
                self.assertEqual(r_chat.json()["reply"], "Flow ran ok")

    def test_chat_falls_back_when_langflow_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "silo.db")
            with patch.dict(os.environ, {
                "SEARCH_SILO_API_TOKEN": "test-tok",
                "LANGFLOW_URL": "https://langflow.example",
                "SEARCH_SILO_DB": db_path,
            }):
                client = TestClient(api.app)
                with patch.object(silo_mapper, "trigger_langflow", side_effect=RuntimeError("langflow down")), \
                     patch.object(api.reg.gemini, "is_configured", return_value=True), \
                     patch.object(api.reg.gemini, "ask", return_value={"answer": "Fallback answer", "citations": []}):
                    r = client.post(
                        "/silo/chat",
                        headers={"Authorization": "Bearer test-tok"},
                        json={"message": "Build silo", "flow_id": "flow-123", "model": "gemini-4-carbon"},
                    )
                self.assertEqual(r.status_code, 200, r.text)
                body = r.json()
                self.assertEqual(body["backend"], "gemini_grounded")
                self.assertEqual(body["reply"], "Fallback answer")
                self.assertIn("langflow down", body["fallback_reason"])


    def test_langfuse_tracer_config_and_batch_send(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(langfuse_tracer.config()["enabled"])
            self.assertIsNone(langfuse_tracer.record_trace("t1", async_send=False))

        sent: list[tuple[str, list]] = []
        with patch.dict(os.environ, {
            "LANGFUSE_HOST": "https://cloud.langfuse.com",
            "LANGFUSE_PUBLIC_KEY": "pk-lf-test",
            "LANGFUSE_SECRET_KEY": "sk-lf-test",
        }), patch.object(langfuse_tracer, "_post_batch", side_effect=lambda h, p, s, b: sent.append((h, b)) or True):
            self.assertTrue(langfuse_tracer.config()["enabled"])
            tid = langfuse_tracer.record_trace("search-silo.test", {"k": 1}, {"ok": True}, async_send=False)
            self.assertIsNotNone(tid)
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0][0], "https://cloud.langfuse.com")
            self.assertEqual(sent[0][1][0]["type"], "trace-create")


if __name__ == "__main__":
    unittest.main()
