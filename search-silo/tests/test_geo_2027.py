"""Tests for 2027 SEO/GEO compliance features:
- Passage-level RAG extractability & fact density
- Deprecated schema detection, Entity anchor & sameAs checks, C2PA provenance hints
- /llms.txt & /llms-full.txt discoverability
- AI Mode query fan-out lattice & mention-vs-citation gap
- Core Web Vitals (INP <= 200ms, LCP <= 2500ms, CLS <= 0.1) & /geo/2027 brief
"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from search_silo import ai_visibility, geo_2027, page_audit
from search_silo.models import SerpItem, SerpResponse
from search_silo.store import Store


SAMPLE_HTML = """<!doctype html>
<html lang="en">
<head>
  <title>UK Construction Adjudication Costs 2026</title>
  <meta name="description" content="Breakdown of UK construction adjudication fees and timelines.">
  <meta name="c2pa-manifest" content="urn:uuid:1234">
  <link rel="canonical" href="https://example.com/adjudication-costs">
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@graph": [
      {"@type": "Organization", "name": "Example Ltd", "sameAs": ["https://www.wikidata.org/wiki/Q1"]},
      {"@type": "Person", "name": "Jane Smith"},
      {"@type": "ProfilePage", "mainEntity": {"@type": "Person", "name": "Jane Smith"}},
      {"@type": "Article", "datePublished": "2026-01-10", "dateModified": "2026-12-01"},
      {"@type": "ClaimReview", "claimReviewed": "Old rich result"}
    ]
  }
  </script>
</head>
<body>
  <h1>UK Construction Adjudication Costs</h1>
  <h2>Typical Adjudicator Fees in 2026</h2>
  <p>Under the Housing Grants Construction and Regeneration Act 1996, a standard UK adjudication takes 28 days and typically costs between £15,000 and £35,000 depending on claim complexity, expert witness input, and whether an oral hearing is requested by either party in the dispute resolution process.</p>
  <table><tr><th>Claim Value</th><th>Typical Fee</th></tr><tr><td>£50,000</td><td>£12,000</td></tr></table>
  <h2>Statutory Timeline and Payment Notices</h2>
  <p>Parties must serve a Referral Notice within 7 days of the Notice of Adjudication. In 2026, 82% of UK adjudications conclude within 42 days when extensions are agreed in writing between the referring party and responding party.</p>
  <h2>Common Risks and Jurisdictional Challenges</h2>
  <ul><li>Failure to establish a crystallised dispute before referral.</li><li>Serving an invalid pay less notice after the final date for payment.</li></ul>
</body>
</html>
"""


class Geo2027Tests(unittest.TestCase):
    def test_parse_html_2027_signals(self) -> None:
        parsed = page_audit.parse_html("https://example.com/adjudication-costs", SAMPLE_HTML)
        self.assertEqual(parsed["deprecated_schema_types"], ["ClaimReview"])
        self.assertIn("Organization", parsed["entity_anchor_types"])
        self.assertIn("ProfilePage", parsed["entity_anchor_types"])
        self.assertEqual(parsed["same_as_links"], ["https://www.wikidata.org/wiki/Q1"])
        self.assertTrue(parsed["has_profile_page"])
        self.assertTrue(parsed["has_c2pa_provenance"])
        p = parsed["passages"]
        self.assertEqual(p["section_count"], 3)
        self.assertGreaterEqual(p["extractable_sections"], 2)
        self.assertGreater(p["fact_signals"], 0)

    def test_ai_readiness_2027_checks(self) -> None:
        with patch.object(page_audit, "allowed_by_robots", return_value=True), \
             patch.object(page_audit, "FETCH", return_value=(200, SAMPLE_HTML, "https://example.com/adjudication-costs")):
            res = ai_visibility.ai_readiness("https://example.com/adjudication-costs")
        by_name = {c["check"]: c for c in res["checks"]}
        self.assertFalse(by_name["no_deprecated_schema"]["passed"])
        self.assertTrue(by_name["entity_identity_anchored"]["passed"])
        self.assertTrue(by_name["rag_passage_extractability"]["passed"])

    def test_llms_txt_check(self) -> None:
        def fake_fetch(url: str):
            if url.endswith("/llms.txt"):
                return (200, "# Example\n- [Costs](https://example.com/costs)\n", url)
            if url.endswith("/llms-full.txt"):
                return (404, "", url)
            return (200, "User-agent: *\nAllow: /\n", url)

        with patch.object(page_audit, "FETCH", side_effect=fake_fetch):
            acc = ai_visibility.ai_crawler_access("https://example.com")
        self.assertTrue(acc["llms_txt"]["llms_txt"])
        self.assertFalse(acc["llms_txt"]["llms_full_txt"])
        self.assertEqual(acc["llms_txt"]["links"], 1)

    def test_geo_2027_brief_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(os.path.join(tmp, "silo.db"))
            try:
                resp = SerpResponse(
                    engine="brave", provider="brave", query="uk adjudication costs",
                    status="ok",
                    items=[
                        SerpItem(position=1, url="https://rival.co.uk/guide", title="Rival Guide", snippet=""),
                        SerpItem(position=2, url="https://example.com/adjudication-costs", title="Own", snippet=""),
                    ],
                )
                store.save_serp(resp, "gb")
                store.save_audit({
                    "url": "https://rival.co.uk/guide", "domain": "rival.co.uk", "status": "ok",
                    "word_count": 1200, "schema_types": ["Article", "FAQPage"],
                    "passages": {"extractability_ratio": 0.75, "fact_signals": 8,
                                 "headings": ["Enforcement Costs in TCC", "Typical Adjudicator Fees"]},
                })
                store.save_audit({
                    "url": "https://example.com/adjudication-costs", "domain": "example.com", "status": "ok",
                    **page_audit.parse_html("https://example.com/adjudication-costs", SAMPLE_HTML),
                })
                store.save_page_speed({
                    "url": "https://example.com/adjudication-costs", "strategy": "mobile",
                    "lab_performance_score": 94, "field_data_available": True,
                    "field_p75": {
                        "INTERACTION_TO_NEXT_PAINT": 140,
                        "LARGEST_CONTENTFUL_PAINT_MS": 1800,
                        "CUMULATIVE_LAYOUT_SHIFT_SCORE": 4,
                    },
                })
                store.save_ai_answer(
                    "uk adjudication costs", "gemini", "gemini_grounded", "ok",
                    "Example notes that UK adjudication costs average £15,000.",
                    ["https://rival.co.uk/guide"], "example.com", ["rival.co.uk"],
                )
                brief = geo_2027.geo_2027_brief(store, "uk adjudication costs", "example.com", "gb")
            finally:
                store.close()

        self.assertEqual(brief["standard"], "SEO-GEO-2027")
        self.assertGreaterEqual(len(brief["query_fanout_lattice"]), 5)
        self.assertIn("Enforcement Costs in TCC", brief["information_gain"]["competitor_subtopics_to_beat"])
        self.assertTrue(brief["ai_mention_vs_citation"]["gemini"]["mention_without_citation"])
        self.assertTrue(brief["core_web_vitals"]["passing"])
        self.assertEqual(brief["core_web_vitals"]["inp_ms"], 140)


if __name__ == "__main__":
    unittest.main()
