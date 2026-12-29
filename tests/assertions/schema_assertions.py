"""
Schema Assertion Functions
Custom assertion helpers for JSON-LD and structured data validation.
"""
import json
from typing import Dict, List, Any, Optional


def assert_valid_jsonld(schema_dict: Dict[str, Any]) -> None:
    """Validate JSON-LD structure for required fields and format.
    
    Args:
        schema_dict: JSON-LD structured data dictionary
        
    Raises:
        AssertionError: If JSON-LD is invalid
    """
    if not isinstance(schema_dict, dict):
        raise AssertionError(f"JSON-LD must be a dictionary, got {type(schema_dict).__name__}")
    
    # Check for required @context
    if '@context' not in schema_dict:
        raise AssertionError("JSON-LD missing required '@context' field")
    
    if schema_dict['@context'] != 'https://schema.org':
        raise AssertionError(f"JSON-LD @context must be 'https://schema.org', got '{schema_dict['@context']}'")
    
    # Check for @type
    if '@type' not in schema_dict:
        raise AssertionError("JSON-LD missing required '@type' field")
    
    # Validate common required fields based on type
    schema_type = schema_dict['@type']
    
    if schema_type == 'Article':
        required_fields = ['headline', 'datePublished', 'author']
        for field in required_fields:
            if field not in schema_dict:
                raise AssertionError(f"Article JSON-LD missing required field: '{field}'")
    
    elif schema_type == 'WebPage':
        required_fields = ['name', 'description']
        for field in required_fields:
            if field not in schema_dict:
                raise AssertionError(f"WebPage JSON-LD missing required field: '{field}'")
    
    elif schema_type == 'Organization':
        required_fields = ['name', 'url']
        for field in required_fields:
            if field not in schema_dict:
                raise AssertionError(f"Organization JSON-LD missing required field: '{field}'")
    
    # Validate URL fields are proper URLs
    url_fields = ['url', 'mainEntityOfPage', 'sameAs']
    for field in url_fields:
        if field in schema_dict:
            value = schema_dict[field]
            if isinstance(value, str) and not value.startswith(('http://', 'https://')):
                raise AssertionError(f"JSON-LD field '{field}' must be a valid URL: '{value}'")


def assert_required_schema_properties(schema_type: str, properties: Dict[str, Any]) -> None:
    """Check that required schema.org properties are present based on type.
    
    Args:
        schema_type: Schema.org type (e.g., 'Article', 'Product')
        properties: Dictionary of schema properties
        
    Raises:
        AssertionError: If required properties are missing
    """
    # Define required properties for common schema types
    required_props = {
        'Article': ['headline', 'datePublished', 'author'],
        'BlogPosting': ['headline', 'datePublished', 'author'],
        'WebPage': ['name', 'description'],
        'Product': ['name', 'description', 'brand'],
        'Organization': ['name', 'url'],
        'LocalBusiness': ['name', 'address', 'telephone'],
        'Person': ['name'],
        'Event': ['name', 'startDate', 'location'],
        'Recipe': ['name', 'author', 'recipeIngredient'],
        'Review': ['itemReviewed', 'reviewRating', 'author'],
    }
    
    if schema_type not in required_props:
        raise AssertionError(f"Unknown schema type: '{schema_type}'")
    
    missing_props = []
    for prop in required_props[schema_type]:
        if prop not in properties:
            missing_props.append(prop)
    
    if missing_props:
        raise AssertionError(
            f"Schema type '{schema_type}' missing required properties: {missing_props}"
        )


def assert_schema_markup_present(html_content: str) -> None:
    """Assert that schema markup is present in HTML content.
    
    Args:
        html_content: HTML content to check
        
    Raises:
        AssertionError: If no schema markup found
    """
    import re
    
    # Look for JSON-LD script tags
    jsonld_pattern = r'<script[^>]*type="application/ld\+json"[^>]*>([\s\S]*?)</script>'
    matches = re.findall(jsonld_pattern, html_content, re.IGNORECASE)
    
    if not matches:
        # Also check for microdata
        microdata_pattern = r'itemscope[^>]*itemtype="https://schema\.org/[^"]+"'
        microdata_matches = re.findall(microdata_pattern, html_content, re.IGNORECASE)
        
        if not microdata_matches:
            raise AssertionError("No schema markup found in HTML content")
    
    # Validate each JSON-LD block
    for match in matches:
        try:
            schema_dict = json.loads(match.strip())
            assert_valid_jsonld(schema_dict)
        except json.JSONDecodeError as e:
            raise AssertionError(f"Invalid JSON-LD syntax: {e}")
        except AssertionError:
            # Re-raise the validation error
            raise


def assert_breadcrumb_structure(breadcrumbs: List[Dict[str, str]]) -> None:
    """Assert valid breadcrumb list structure.
    
    Args:
        breadcrumbs: List of breadcrumb items with 'name' and 'url' keys
        
    Raises:
        AssertionError: If breadcrumb structure is invalid
    """
    if not breadcrumbs:
        raise AssertionError("Breadcrumb list cannot be empty")
    
    for i, crumb in enumerate(breadcrumbs):
        if not isinstance(crumb, dict):
            raise AssertionError(f"Breadcrumb item {i} must be a dictionary, got {type(crumb).__name__}")
        
        if 'name' not in crumb:
            raise AssertionError(f"Breadcrumb item {i} missing 'name' field")
        
        if 'url' not in crumb:
            raise AssertionError(f"Breadcrumb item {i} missing 'url' field")
        
        if not crumb['url'].startswith(('http://', 'https://', '/')):
            raise AssertionError(f"Breadcrumb item {i} URL must be absolute or root-relative: '{crumb['url']}'")
    
    # Home should be first
    if breadcrumbs[0].get('name', '').lower() not in ['home', 'main', '首页']:
        raise AssertionError("First breadcrumb should be 'Home'")


def assert_faq_schema_structure(faq_items: List[Dict[str, str]]) -> None:
    """Assert valid FAQ schema structure.
    
    Args:
        faq_items: List of FAQ items with 'question' and 'answer' keys
        
    Raises:
        AssertionError: If FAQ structure is invalid
    """
    if len(faq_items) < 2:
        raise AssertionError(f"FAQ schema should have at least 2 items, got {len(faq_items)}")
    
    for i, item in enumerate(faq_items):
        if not isinstance(item, dict):
            raise AssertionError(f"FAQ item {i} must be a dictionary, got {type(item).__name__}")
        
        if 'question' not in item:
            raise AssertionError(f"FAQ item {i} missing 'question' field")
        
        if 'answer' not in item:
            raise AssertionError(f"FAQ item {i} missing 'answer' field")
        
        if not item['question'].strip():
            raise AssertionError(f"FAQ item {i} question cannot be empty")
        
        if not item['answer'].strip():
            raise AssertionError(f"FAQ item {i} answer cannot be empty")
        
        if len(item['answer']) < 20:
            raise AssertionError(f"FAQ item {i} answer too short ({len(item['answer'])} chars), minimum 20")
