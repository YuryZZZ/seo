"""
Schema Markup Automator (D4)
Extracts, validates, and generates JSON-LD schema.org markup.
"""
import json
import re
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from enum import Enum

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.automators.base_automator import BaseAutomator, AutomatorResult


class SchemaType(Enum):
    ARTICLE = "Article"
    PRODUCT = "Product"
    LOCAL_BUSINESS = "LocalBusiness"
    FAQ_PAGE = "FAQPage"
    HOW_TO = "HowTo"
    BREADCRUMB_LIST = "BreadcrumbList"
    WEB_PAGE = "WebPage"
    ORGANIZATION = "Organization"


@dataclass
class SchemaMarkupAutomator(BaseAutomator):
    """Analyzes and generates JSON-LD schema.org markup for SEO."""
    
    field_id: str = "D4"
    description: str = "Schema markup analysis and generation"
    automation_level: str = "full"
    requires_api: bool = False
    
    SUPPORTED_TYPES: tuple = (
        "Article", "Product", "LocalBusiness", "FAQPage", 
        "HowTo", "BreadcrumbList", "WebPage", "Organization"
    )
    
    def analyze(self, html_content: str) -> AutomatorResult:
        """
        Extract and validate JSON-LD schemas from HTML content.
        
        Args:
            html_content: Raw HTML content to analyze
            
        Returns:
            AutomatorResult with schemas, types, validity, and errors
        """
        errors: List[str] = []
        schemas: List[Dict[str, Any]] = []
        schema_types: List[str] = []
        
        # Extract JSON-LD script tags
        json_ld_pattern = r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>'
        matches = re.findall(json_ld_pattern, html_content, re.DOTALL | re.IGNORECASE)
        
        for i, match in enumerate(matches):
            try:
                schema = json.loads(match.strip())
                schemas.append(schema)
                
                # Handle @graph containers
                if "@graph" in schema:
                    for item in schema.get("@graph", []):
                        schema_type = item.get("@type", "Unknown")
                        if isinstance(schema_type, list):
                            schema_types.extend(schema_type)
                        else:
                            schema_types.append(schema_type)
                else:
                    schema_type = schema.get("@type", "Unknown")
                    if isinstance(schema_type, list):
                        schema_types.extend(schema_type)
                    else:
                        schema_types.append(schema_type)
                        
            except json.JSONDecodeError as e:
                errors.append(f"Schema {i+1}: Invalid JSON - {str(e)}")
        
        # Validate schemas
        validation_errors = self._validate_schemas(schemas)
        errors.extend(validation_errors)
        
        is_valid = len(validation_errors) == 0 and len(schemas) > 0
        
        return AutomatorResult(
            success=True,
            data={
                "schemas": schemas,
                "schema_types": list(set(schema_types)),
                "schema_count": len(schemas),
                "is_valid": is_valid,
                "errors": errors,
                "has_valid_structure": len(schemas) > 0
            },
            metadata={
                "field_id": self.field_id,
                "analyzer": "SchemaMarkupAutomator"
            }
        )
    
    def _validate_schemas(self, schemas: List[Dict[str, Any]]) -> List[str]:
        """Validate schema structure and required fields."""
        errors = []
        
        for i, schema in enumerate(schemas):
            # Check @context
            if "@context" not in schema:
                errors.append(f"Schema {i+1}: Missing @context property")
            
            # Check @type
            if "@type" not in schema and "@graph" not in schema:
                errors.append(f"Schema {i+1}: Missing @type property")
            
            # Type-specific validation
            schema_type = schema.get("@type", "")
            if schema_type == "Article":
                if "headline" not in schema:
                    errors.append(f"Schema {i+1}: Article missing 'headline'")
                if "datePublished" not in schema:
                    errors.append(f"Schema {i+1}: Article missing 'datePublished'")
            elif schema_type == "Product":
                if "name" not in schema:
                    errors.append(f"Schema {i+1}: Product missing 'name'")
            elif schema_type == "LocalBusiness":
                if "name" not in schema:
                    errors.append(f"Schema {i+1}: LocalBusiness missing 'name'")
            elif schema_type == "FAQPage":
                if "mainEntity" not in schema:
                    errors.append(f"Schema {i+1}: FAQPage missing 'mainEntity'")
            elif schema_type == "HowTo":
                if "step" not in schema:
                    errors.append(f"Schema {i+1}: HowTo missing 'step'")
                    
        return errors
    
    def generate(self, schema_type: str, data: Dict[str, Any]) -> str:
        """
        Generate JSON-LD script tag for given schema type.
        
        Args:
            schema_type: Type of schema (Article, Product, etc.)
            data: Schema data dictionary
            
        Returns:
            HTML script tag with JSON-LD markup
        """
        if schema_type not in self.SUPPORTED_TYPES:
            raise ValueError(f"Unsupported schema type: {schema_type}")
        
        schema = {
            "@context": "https://schema.org",
            "@type": schema_type,
            **data
        }
        
        json_str = json.dumps(schema, ensure_ascii=False, indent=2)
        return f'<script type="application/ld+json">\n{json_str}\n</script>'
    
    def generate_article(self, headline: str, url: str, image: str, 
                         date_published: str, date_modified: str,
                         author: str, publisher: str) -> str:
        """Generate Article schema."""
        data = {
            "headline": headline,
            "url": url,
            "image": image,
            "datePublished": date_published,
            "dateModified": date_modified,
            "author": {"@type": "Person", "name": author},
            "publisher": {"@type": "Organization", "name": publisher}
        }
        return self.generate("Article", data)
    
    def generate_faq(self, questions: List[Dict[str, str]]) -> str:
        """Generate FAQPage schema from list of {question, answer} dicts."""
        entities = []
        for qa in questions:
            entities.append({
                "@type": "Question",
                "name": qa.get("question", ""),
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": qa.get("answer", "")
                }
            })
        return self.generate("FAQPage", {"mainEntity": entities})
    
    def generate_breadcrumb(self, items: List[Dict[str, str]]) -> str:
        """Generate BreadcrumbList schema from list of {name, url} dicts."""
        elements = []
        for i, item in enumerate(items, 1):
            elements.append({
                "@type": "ListItem",
                "position": i,
                "name": item.get("name", ""),
                "item": item.get("url", "")
            })
        return self.generate("BreadcrumbList", {"itemListElement": elements})
