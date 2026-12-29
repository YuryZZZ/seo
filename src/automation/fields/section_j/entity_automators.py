"""
Section J: Entity SEO & Knowledge Graph Field Automators
Implements automation for J1-J5 fields based on 2025 research.
"""
from typing import Any, Dict, List, Optional
from ..base_automator import (
    BaseFieldAutomator, FieldSpec, FieldType, AutomationLevel, ValidationResult
)
import re
import json
import logging

logger = logging.getLogger(__name__)


class EntityCoverageScoreAutomator(BaseFieldAutomator):
    """
    Calculates Entity Coverage Score.
    
    Research basis (2025):
    - Google Knowledge Graph: 54B entities, 1.6T facts
    - 36% more likely in AI summaries with comprehensive schema
    - Entity disambiguation via sameAs critical
    - Only 12.4% domains use structured data (massive opportunity)
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="J1",
            name="Entity Coverage Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Calculate entity coverage score."""
        content = input_data.get('post_content', '')
        schema_data = input_data.get('D4', {})
        
        score = 0.0
        
        # Named entities detection (40 points)
        entity_patterns = {
            'persons': r'\b[A-Z][a-z]+ [A-Z][a-z]+\b',
            'organizations': r'\b[A-Z][A-Z]{2,}\b|\b[A-Z][a-z]+ (Inc|Corp|LLC|Ltd)\b',
            'locations': r'\b[A-Z][a-z]+ (City|State|Country|Street)\b',
            'dates': r'\b\d{4}\b|\b(January|February|March|April|May|June|July|August|September|October|November|December)\b',
            'numbers': r'\b\d+(?:\.\d+)?%?\b',
        }
        
        entity_count = 0
        for entity_type, pattern in entity_patterns.items():
            matches = re.findall(pattern, content)
            entity_count += len(matches)
        
        if entity_count > 20:
            score += 40
        elif entity_count > 10:
            score += 30
        elif entity_count > 5:
            score += 20
        else:
            score += 10
        
        # Schema markup presence (30 points)
        if schema_data:
            score += 15
            entity_schemas = ['Person', 'Organization', 'Place', 'Event', 'Product']
            for schema_type in entity_schemas:
                if schema_type in str(schema_data):
                    score += 3
        
        # Entity density (30 points)
        word_count = len(content.split())
        if word_count > 5:
            entity_density = (entity_count / word_count) * 100
            # Optimal: 2-5% entity density
            if 2 <= entity_density <= 5:
                score += 30
            elif 1 <= entity_density <= 7:
                score += 20
            else:
                score += 10
        
        return ValidationResult(True, min(score, 100.0))


class SchemaCompletenessScoreAutomator(BaseFieldAutomator):
    """
    Calculates Schema Completeness Score.
    
    Research basis (2025):
    - Only 12.4% domains use structured data - massive opportunity
    - 72.6% first-page results have schema markup
    - JSON-LD preferred format (41% adoption)
    - 800+ Schema.org types available
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="J2",
            name="Schema Completeness Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Calculate schema completeness score."""
        schema_data = input_data.get('D4', {})
        content_type = input_data.get('content_type', 'Article')
        
        score = 0.0
        
        if not schema_data:
            return ValidationResult(True, 0.0, warnings=["No schema markup detected"])
        
        # Required fields by schema type (40 points)
        required_fields = {
            'Article': ['headline', 'author', 'datePublished', 'image'],
            'Product': ['name', 'description', 'brand', 'offers'],
            'LocalBusiness': ['name', 'address', 'telephone'],
            'Person': ['name', 'url'],
            'FAQPage': ['mainEntity'],
        }
        
        schema_type = schema_data.get('@type', 'Thing')
        required = required_fields.get(schema_type, [])
        
        if required:
            present = sum(1 for field in required if field in schema_data)
            score += (present / len(required)) * 40
        
        # JSON-LD format (20 points)
        if '@context' in schema_data and '@type' in schema_data:
            score += 20
        
        # Additional properties (20 points)
        optional_properties = ['description', 'image', 'url', 'sameAs', 'about', 'mentions']
        present = sum(1 for prop in optional_properties if prop in schema_data)
        score += min(present * 3.33, 20)
        
        # Validity (20 points)
        # Check for common schema errors
        has_errors = False
        if '@type' not in schema_data:
            has_errors = True
        if '@context' not in schema_data:
            has_errors = True
        
        score += 0 if has_errors else 20
        
        return ValidationResult(True, min(score, 100.0))


class KnowledgeGraphMIDAutomator(BaseFieldAutomator):
    """
    Extracts Knowledge Graph MID (Machine ID).
    
    Research basis (2025):
    - Google Knowledge Graph has 54B entities, 1.6T facts
    - MID format: /m/0xxxx or /g/1xxxx
    - Entity Reconciliation API outputs cloud_kg_mid
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="J3",
            name="Knowledge Graph MID",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.SEMI,  # Requires API
            required=False
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Extract Knowledge Graph MID."""
        schema_data = input_data.get('D4', {})
        entity_name = input_data.get('A2', '')  # Focus keyword as entity
        
        # Check if MID already in schema
        if isinstance(schema_data, dict):
            # Check @id field
            mid = schema_data.get('@id', '')
            if mid and ('/m/' in mid or '/g/' in mid):
                return ValidationResult(True, mid)
            
            # Check sameAs for KG links
            same_as = schema_data.get('sameAs', [])
            if isinstance(same_as, list):
                for url in same_as:
                    if 'google.com/entity' in url or 'knowledge-graph' in url:
                        return ValidationResult(True, url)
        
        # In production, would call Google Knowledge Graph API
        # For now, return placeholder with warning
        warnings = [
            "MID requires Google Knowledge Graph API lookup",
            f"Entity: {entity_name}",
            "Use Entity Reconciliation API for cloud_kg_mid"
        ]
        
        return ValidationResult(
            True, 
            f"PENDING_API_LOOKUP:{entity_name}",
            warnings=warnings
        )


class EntityDisambiguationScoreAutomator(BaseFieldAutomator):
    """
    Calculates Entity Disambiguation Score.
    
    Research basis (2025):
    - Entity disambiguation via sameAs critical
    - Reduces ambiguity (e.g., Jaguar animal vs car vs sports team)
    - Links to authoritative sources (Wikipedia, Wikidata)
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="J4",
            name="Entity Disambiguation Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Calculate entity disambiguation score."""
        schema_data = input_data.get('D4', {})
        content = input_data.get('post_content', '')
        
        score = 0.0
        
        # sameAs links (50 points) - most important
        same_as_sources = {
            'wikipedia.org': 20,
            'wikidata.org': 15,
            'linkedin.com': 5,
            'crunchbase.com': 5,
            'official website': 5,
        }
        
        if isinstance(schema_data, dict):
            same_as = schema_data.get('sameAs', [])
            if isinstance(same_as, list):
                for url in same_as:
                    for source, points in same_as_sources.items():
                        if source in url.lower():
                            score += points
        
        # Contextual clues in content (30 points)
        disambiguation_signals = [
            (r'\(.*\)', 5),  # Parenthetical clarifications
            (r'also known as', 5),
            (r'refers to', 5),
            (r'is a (type of|kind of)', 5),
            (r'not to be confused with', 10),
        ]
        
        for pattern, points in disambiguation_signals:
            if re.search(pattern, content, re.IGNORECASE):
                score += points
        
        # Schema type specificity (20 points)
        if isinstance(schema_data, dict):
            schema_type = schema_data.get('@type', 'Thing')
            # More specific types score higher
            specificity_bonus = {
                'Thing': 0,
                'Article': 5,
                'TechArticle': 10,
                'APIReference': 15,
                'Person': 10,
                'Organization': 10,
                'LocalBusiness': 15,
            }
            score += specificity_bonus.get(schema_type, 5)
        
        return ValidationResult(True, min(score, 100.0))


class SemanticRelevanceScoreAutomator(BaseFieldAutomator):
    """
    Calculates Semantic Relevance Score.
    
    Research basis (2025):
    - Measures topic completeness
    - LSI keyword coverage
    - Entity relationships
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="J5",
            name="Semantic Relevance Score",
            field_type=FieldType.FLOAT,
            automation_level=AutomationLevel.AUTO,
            required=False,
            min_value=0,
            max_value=100
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        """Calculate semantic relevance score."""
        focus_kw = input_data.get('A2', '')
        secondary_kw = input_data.get('B9', [])
        related_kw = input_data.get('B11', [])
        content = input_data.get('post_content', '')
        
        score = 0.0
        
        # Primary keyword density (25 points)
        if focus_kw:
            kw_count = content.lower().count(focus_kw.lower())
            word_count = len(content.split())
            if word_count > 5:
                density = (kw_count / word_count) * 100
                # Optimal density: 1-2%
                if 0.5 <= density <= 2.0:
                    score += 25
                elif 0.3 <= density <= 3.0:
                    score += 15
                else:
                    score += 5
        
        # Secondary keyword coverage (25 points)
        if isinstance(secondary_kw, list) and secondary_kw:
            covered = sum(1 for kw in secondary_kw if kw.lower() in content.lower())
            coverage = covered / len(secondary_kw)
            score += coverage * 25
        
        # Related keyphrases coverage (25 points)
        if isinstance(related_kw, list) and related_kw:
            covered = sum(1 for kw in related_kw if kw.lower() in content.lower())
            coverage = covered / len(related_kw)
            score += coverage * 25
        
        # Semantic variety (25 points)
        semantic_indicators = [
            'example', 'such as', 'including', 'like',
            'however', 'although', 'because', 'therefore',
            'firstly', 'secondly', 'finally', 'in conclusion'
        ]
        
        semantic_count = sum(1 for indicator in semantic_indicators 
                           if indicator in content.lower())
        score += min(semantic_count * 2.5, 25)
        
        return ValidationResult(True, min(score, 100.0))
