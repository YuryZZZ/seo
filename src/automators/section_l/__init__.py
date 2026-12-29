"""
Section L: Entity Schema Automators (L1-L5)
Generates JSON-LD structured data for SEO optimization.
"""
from .entity_schema_automator import EntitySchemaAutomator
from .local_business_automator import LocalBusinessAutomator
from .organization_schema_automator import OrganizationSchemaAutomator

__all__ = [
    "EntitySchemaAutomator",
    "LocalBusinessAutomator",
    "OrganizationSchemaAutomator",
]
