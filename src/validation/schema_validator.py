"""
Schema Validator Module
Validates JSON-LD structured data against Schema.org specifications.
"""
from typing import Dict, Any, List, Tuple
from dataclasses import dataclass
import json
import re

@dataclass
class SchemaValidationResult:
    valid: bool
    schema_type: str
    errors: List[str]
    warnings: List[str]
    completeness_score: float
    dom_fidelity_score: float
    recommendations: List[str]

class SchemaValidator:
    """
    Validates JSON-LD schema markup.
    
    Key Statistics (2025):
    - 72.6% of first-page results use schema markup
    - Only 12.4% of domains use structured data
    - 36% more likely in AI summaries with comprehensive schema
    - 800+ Schema.org types available
    """
    
    REQUIRED_SCHEMA_TYPES = {
        'Article': ['headline', 'author', 'datePublished', 'image', 'publisher'],
        'FAQPage': ['mainEntity'],
        'HowTo': ['name', 'step'],
        'Person': ['name'],
        'Organization': ['name', 'url'],
        'BreadcrumbList': ['itemListElement'],
        'VideoObject': ['name', 'thumbnailUrl', 'uploadDate'],
        'LocalBusiness': ['name', 'address', 'telephone']
    }
    
    def validate(self, schema_markup: Any, page_content: str = None) -> SchemaValidationResult:
        """Validate JSON-LD schema markup"""
        
        errors = []
        warnings = []
        recommendations = []
        
        # Parse schema if string
        if isinstance(schema_markup, str):
            try:
                schema = json.loads(schema_markup)
            except json.JSONDecodeError as e:
                return SchemaValidationResult(
                    valid=False,
                    schema_type='Unknown',
                    errors=[f"Invalid JSON: {str(e)}"],
                    warnings=[],
                    completeness_score=0.0,
                    dom_fidelity_score=0.0,
                    recommendations=["Fix JSON syntax errors"]
                )
        else:
            schema = schema_markup
        
        # Detect schema type
        schema_type = self._detect_schema_type(schema)
        
        # Validate required fields
        errors.extend(self._validate_required_fields(schema, schema_type))
        
        # Validate field formats
        warnings.extend(self._validate_field_formats(schema))
        
        # Calculate completeness
        completeness = self._calculate_completeness(schema, schema_type)
        
        # Calculate DOM fidelity
        dom_fidelity = self._calculate_dom_fidelity(schema, page_content) if page_content else 100.0
        
        # Generate recommendations
        recommendations = self._generate_recommendations(schema, schema_type, completeness)
        
        return SchemaValidationResult(
            valid=len(errors) == 0,
            schema_type=schema_type,
            errors=errors,
            warnings=warnings,
            completeness_score=completeness,
            dom_fidelity_score=dom_fidelity,
            recommendations=recommendations
        )
    
    def _detect_schema_type(self, schema: Dict) -> str:
        """Detect the primary schema type"""
        if '@type' in schema:
            return schema['@type']
        if '@graph' in schema:
            for item in schema['@graph']:
                if '@type' in item:
                    return item['@type']
        return 'Unknown'
    
    def _validate_required_fields(self, schema: Dict, schema_type: str) -> List[str]:
        """Validate required fields for schema type"""
        errors = []
        
        required = self.REQUIRED_SCHEMA_TYPES.get(schema_type, [])
        
        for field in required:
            if field not in schema:
                errors.append(f"Missing required field: {field}")
        
        # Check @context
        if '@context' not in schema:
            errors.append("Missing @context (should be 'https://schema.org'")
        elif schema['@context'] != 'https://schema.org':
            errors.append(f"Invalid @context: {schema['@context']}")
        
        return errors
    
    def _validate_field_formats(self, schema: Dict) -> List[str]:
        """Validate field format correctness"""
        warnings = []
        
        # Validate URLs
        url_fields = ['url', 'image', 'thumbnailUrl', 'logo', 'sameAs']
        for field in url_fields:
            if field in schema:
                value = schema[field]
                if isinstance(value, str) and not value.startswith('http'):
                    warnings.append(f"{field} should be a valid URL")
        
        # Validate dates
        date_fields = ['datePublished', 'dateModified', 'uploadDate']
        for field in date_fields:
            if field in schema:
                value = schema[field]
                if isinstance(value, str) and not re.match(r'\d{4}-\d{2}-\d{2}', value):
                    warnings.append(f"{field} should be ISO 8601 date format")
        
        return warnings
    
    def _calculate_completeness(self, schema: Dict, schema_type: str) -> float:
        """Calculate schema completeness score"""
        if schema_type == 'Unknown':
            return 0.0
        
        required = self.REQUIRED_SCHEMA_TYPES.get(schema_type, [])
        if not required:
            return 50.0  # Unknown type, give base score
        
        present = sum(1 for f in required if f in schema)
        base_score = (present / len(required)) * 70
        
        # Bonus for extra fields
        extra_fields = len(schema) - len(required)
        bonus = min(30.0, extra_fields * 3)
        
        return min(100.0, base_score + bonus)
    
    def _calculate_dom_fidelity(self, schema: Dict, page_content: str) -> float:
        """Calculate 1:1 DOM fidelity score (schema must match visible content)"""
        if not page_content:
            return 100.0
        
        score = 100.0
        
        # Check if schema headline matches page title
        if 'headline' in schema:
            if schema['headline'].lower() not in page_content.lower():
                score -= 20.0
        
        # Check if schema description matches page content
        if 'description' in schema:
            if schema['description'].lower() not in page_content.lower():
                score -= 20.0
        
        # Check if author name is in page
        if 'author' in schema:
            author = schema['author']
            if isinstance(author, dict):
                author_name = author.get('name', '')
            else:
                author_name = str(author)
            if author_name.lower() not in page_content.lower():
                score -= 15.0
        
        return max(0.0, score)
    
    def _generate_recommendations(self, schema: Dict, schema_type: str, 
                                   completeness: float) -> List[str]:
        recs = []
        
        if completeness < 70:
            required = self.REQUIRED_SCHEMA_TYPES.get(schema_type, [])
            missing = [f for f in required if f not in schema]
            if missing:
                recs.append(f"Add missing fields: {', '.join(missing[:3])}")
        
        if schema_type == 'Article':
            if 'author' not in schema:
                recs.append("Add Person schema for author")
            if 'publisher' not in schema:
                recs.append("Add Organization schema for publisher")
        
        if 'FAQPage' not in str(schema) and 'HowTo' not in str(schema):
            recs.append("Consider adding FAQPage or HowTo schema for AI citation boost")
        
        if 'sameAs' not in schema:
            recs.append("Add sameAs links to social profiles and Wikipedia")
        
        return recs
