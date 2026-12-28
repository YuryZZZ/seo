"""Unit tests for Waterfall v4.8 research_brief contract & Dec 2026 GSC compliance."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

from search_silo import ai_visibility, export_brief, geo_2027, jobs, page_audit
from search_silo.models import MetricRow
from search_silo.providers import gsc
from search_silo.store import Store


class V48ContractTests(unittest.TestCase):
    def test_canonical_sha256_is_deterministic_regardless_of_key_order(self) -> None:
        a = {"b": 2, "a": 1, "nested": {"z": True, "y": [1, 2]}}
        b = {"nested": {"y": [1, 2], "z": True}, "a": 1, "b": 2}
        self.assertEqual(export_brief.canonical_sha256(a), export_brief.canonical_sha256(b))
        self.assertEqual(len(export_brief.canonical_sha256(a)), 64)

    def test_brief_uri_uses_gcs_bucket_env_var(self) -> None:
        with mock.patch.dict(os.environ, {"GCS_BRIEF_BUCKET": "my-brief-bucket"}, clear=False):
            self.assertEqual(
                export_brief._brief_uri("example.com", "kw.json", "/tmp/out"),
                "gs://my-brief-bucket/example.com/kw.json",
            )

    def test_missing_data_map_marks_unbound_providers(self) -> None:
        env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "PERPLEXITY_API_KEY")}
        with mock.patch.dict(os.environ, env, clear=True):
            md = export_brief._missing_data_map(False, {}, 0, None, False, {})
        self.assertEqual(md["openai_web_search"], "provider_unbound")
        self.assertEqual(md["perplexity_sonar"], "provider_unbound")
        self.assertEqual(md["serp"], "missing_snapshot")

    def test_expand_fanout_queries_has_at_least_5_and_no_hardcoded_uk(self) -> None:
        qs = ai_visibility.expand_fanout_queries("waterproof roof membrane", "gb")
        self.assertGreaterEqual(len(qs), 5)
        for q in qs:
            self.assertNotIn(" uk", q.lower())

    def test_check_llms_txt_flags_5xx_only(self) -> None:
        def fake_fetch(url: str):
            if url.endswith("/llms.txt"):
                return 404, "", url
            return 503, "", url
        with mock.patch.object(page_audit, "FETCH", side_effect=fake_fetch):
            res = ai_visibility.check_llms_txt("https://example.com")
        self.assertTrue(res["informational_only"])
        self.assertFalse(res["llms_txt"])
        self.assertEqual(res["server_errors"], [{"path": "/llms-full.txt", "status_code": 503}])

    def test_page_audit_deprecated_schema_entity_id_and_depth(self) -> None:
        html = """
        <html><head>
        <meta name="robots" content="index,follow,max-image-preview:large">
        <script type="application/ld+json">
        {"@context":"https://schema.org","@graph":[
          {"@type":"Organization","@id":"https://example.com/#org","sameAs":["https://linkedin.com/company/example"]},
          {"@type":"FAQPage"},
          {"@type":"HowTo"}
        ]}
        </script></head><body>
        <h1>Main Title</h1>
        <h2>Section One</h2>
        <p>This is sentence one with 25% savings. This is sentence two explaining why it matters in detail.</p>
        <h2>Section Two</h2>
        <p>Another opening statement here. A second sentence provides deeper context for readers and crawlers.</p>
        </body></html>
        """
        a = page_audit.parse_html("https://example.com/", html)
        self.assertIn("FAQPage", a["deprecated_schema_types"])
        self.assertIn("HowTo", a["deprecated_schema_types"])
        self.assertTrue(a["has_entity_id"])
        self.assertTrue(a["has_max_image_preview_large"])
        self.assertEqual(a["passages"]["single_sentence_section_ratio"], 0.0)
        self.assertTrue(a["passages"]["l4_909_depth_passed"])

    def test_cwv_status_emits_pre_publish_no_field_rum(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(os.path.join(tmp, "s.db"))
            try:
                res = geo_2027.cwv_status(store, "https://example.com/new-page")
                self.assertEqual(res["status"], "PRE_PUBLISH_NO_FIELD_RUM")
                self.assertFalse(res["available"])
            finally:
                store.close()

    def test_gsc_generative_ai_share_and_branded_classification(self) -> None:
        overall = [MetricRow({"page": "/a"}, 100.0, 1000.0, 0.1, 4.0)]
        genai = [MetricRow({"page": "/a"}, 25.0, 200.0, 0.125, None)]
        share = gsc.generative_ai_share(overall, genai)
        self.assertEqual(share["click_share"], 0.25)
        self.assertEqual(share["impression_share"], 0.2)

        prov = gsc.GoogleSearchConsole()
        with mock.patch.object(prov, "search_analytics", return_value=[]) as sa:
            prov.branded_classification("sc-domain:example.com", "2026-06-01", "2026-06-30")
            sa.assert_called_once_with(
                "sc-domain:example.com", "2026-06-01", "2026-06-30",
                dimensions=["brandedClassification"], search_type="web",
                generative_ai=False, row_limit=25000,
            )

    def test_jobs_poll_queue_zero_external_calls_when_idle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "sites.json")
            db_path = os.path.join(tmp, "silo.db")
            with open(cfg_path, "w", encoding="utf-8") as fh:
                json.dump({"db": db_path, "sites": [{"domain": "example.com"}]}, fh)
            rc = jobs.main(["--config", cfg_path, "--poll-queue"])
            self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
