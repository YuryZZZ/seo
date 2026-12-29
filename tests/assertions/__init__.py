"""
SEO Assertion Helpers
Custom assertion functions for SEO validations.
"""

from .seo_assertions import (
    assert_valid_seo_score,
    assert_keyword_present,
    assert_title_length,
    assert_meta_description_length,
    assert_heading_structure,
)

from .schema_assertions import (
    assert_valid_jsonld,
    assert_required_schema_properties,
)

from .performance_assertions import (
    assert_page_load_time,
    assert_core_web_vitals,
)

__all__ = [
    'assert_valid_seo_score',
    'assert_keyword_present',
    'assert_title_length',
    'assert_meta_description_length',
    'assert_heading_structure',
    'assert_valid_jsonld',
    'assert_required_schema_properties',
    'assert_page_load_time',
    'assert_core_web_vitals',
]
