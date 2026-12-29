import json
from typing import List, Dict, Any

class DataValidator:
    def __init__(self):
        # Core 80 columns as defined in project context
        self.core_columns = [
            "post_id", "post_title", "post_content", "post_excerpt",
            "seo_title", "meta_description", "focus_keyword",
            "canonical_url", "url_slug", "schema_type", "schema_markup"
        ]
        # Adding more based on context
        self.extended_groups = [
            "serp_snapshot_raw", "paa_extraction", "competitor_missing_gaps",
            "primary_entity_mid", "about_schema_urls", "mentions_schema_urls",
            "bluf_paragraph", "snippet_bait_block"
        ]
        self.all_required = self.core_columns + self.extended_groups

    def validate_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        missing = [col for col in self.all_required if col not in row]
        return {
            "is_valid": len(missing) == 0,
            "missing_count": len(missing),
            "missing_columns": missing,
            "column_count": len(row)
        }

if __name__ == "__main__":
    # Test validation
    validator = DataValidator()
    test_row = {"post_id": 1, "post_title": "Test"}
    print(validator.validate_row(test_row))
