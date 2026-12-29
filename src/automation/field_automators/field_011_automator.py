"""
Field 011 Automator: Structured Data Validation
Checks schema markup shape and required keys.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field011Automator(BaseAutomator):
    """Validate schema markup presence and basics."""

    def automate(self, context: Dict[str, Any]) -> Any:
        schema = context.get("schema_markup")
        if isinstance(schema, dict) and schema:
            required = ["@context", "@type"]
            missing = [k for k in required if k not in schema]
            return {
                "is_valid": not missing,
                "missing": missing,
                "schema_type": schema.get("@type", ""),
            }
        return {
            "is_valid": False,
            "missing": ["@context", "@type"],
            "schema_type": "",
        }

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, dict):
            return False, "Schema validation result must be a dictionary"
        if "is_valid" not in value:
            return False, "Schema validation result missing is_valid"
        if "missing" not in value:
            return False, "Schema validation result missing missing"
        if not isinstance(value["missing"], list):
            return False, "Schema validation result missing must be a list"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, dict):
            return 0.0
        missing = value.get("missing", [])
        if not isinstance(missing, list):
            return 0.0
        if not missing:
            return 1.0
        if len(missing) == 1:
            return 0.6
        return 0.2
