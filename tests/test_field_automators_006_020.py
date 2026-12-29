"""Tests for field automators 006-020."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from automation.field_automators.field_006_automator import Field006Automator
from automation.field_automators.field_007_automator import Field007Automator
from automation.field_automators.field_008_automator import Field008Automator
from automation.field_automators.field_009_automator import Field009Automator
from automation.field_automators.field_010_automator import Field010Automator
from automation.field_automators.field_011_automator import Field011Automator
from automation.field_automators.field_012_automator import Field012Automator
from automation.field_automators.field_013_automator import Field013Automator
from automation.field_automators.field_014_automator import Field014Automator
from automation.field_automators.field_015_automator import Field015Automator
from automation.field_automators.field_016_automator import Field016Automator
from automation.field_automators.field_017_automator import Field017Automator
from automation.field_automators.field_018_automator import Field018Automator
from automation.field_automators.field_019_automator import Field019Automator
from automation.field_automators.field_020_automator import Field020Automator


BASE_CONTEXT = {
    "post_title": "Complete Technical SEO Guide for 2026",
    "focus_keyword": "technical seo",
    "canonical_url": "https://example.com/technical-seo-guide",
    "page_url": "https://example.com/technical-seo-guide",
    "schema_markup": {"@context": "https://schema.org", "@type": "Article"},
    "post_content": """
<h1>Complete Technical SEO Guide for 2026</h1>
<p>Example content paragraph.</p>
<a href="/internal-page">Internal</a>
<a href="https://docs.python.org/3/">External</a>
""",
    "site_name": "ExampleSite",
    "site_url": "https://example.com",
    "robots_meta": "index, follow",
    "mobile_friendly": True,
}


def _assert_standard_contract(automator, context):
    value = automator.automate(context)
    valid, error = automator.validate(value)
    assert isinstance(valid, bool)
    assert isinstance(error, str)
    assert valid, error
    score = automator.score(value)
    assert 0.0 <= score <= 1.0


def test_automators_006_020_standard_contract():
    automators = [
        Field006Automator(),
        Field007Automator(),
        Field008Automator(),
        Field009Automator(),
        Field010Automator(),
        Field011Automator(),
        Field012Automator(),
        Field013Automator(),
        Field014Automator(),
        Field015Automator(),
        Field016Automator(),
        Field017Automator(),
        Field018Automator(),
        Field019Automator(),
        Field020Automator(),
    ]
    for automator in automators:
        _assert_standard_contract(automator, BASE_CONTEXT)


def test_field_009_draft_pages_get_noindex():
    value = Field009Automator().automate({"is_draft": True})
    assert value == "noindex, nofollow"


def test_field_010_includes_x_default():
    value = Field010Automator().automate(BASE_CONTEXT)
    assert "x-default" in value


def test_field_015_respects_noindex():
    value = Field015Automator().automate({"robots_meta": "noindex, follow"})
    assert value is False


def test_field_018_and_019_count_links():
    internal = Field018Automator().automate({"internal_links": ["/a", "/b", "/c"]})
    external = Field019Automator().automate({"external_links": ["https://a.com", "https://b.com"]})
    assert internal == 3
    assert external == 2


def test_field_020_summary_contains_passed_failed():
    value = Field020Automator().automate(
        {
            "canonical_url": "http://example.com/no-ssl",
            "robots_meta": "",
            "xml_sitemap_inclusion": False,
            "mobile_friendly": True,
            "schema_markup": {},
        }
    )
    assert "passed=" in value
    assert "failed=" in value
