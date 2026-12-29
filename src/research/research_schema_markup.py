"""
Schema Markup Research Module
Research on JSON-LD structured data optimization for 2025-2026.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class SchemaInsight:
    metric: str
    value: float
    source: str

class SchemaMarkupResearcher:
    """
    Research module for Schema Markup and JSON-LD optimization.
    
    Key Statistics (2025):
    - 800+ Schema.org types available
    - Only 12.4% of domains use structured data
    - 72.6% of first-page results use schema
    - FAQPage 2.3x more likely cited by Perplexity
    - 36% more likely in AI summaries with comprehensive schema
    - Schema MUST match visible DOM content exactly
    """
    
    PRIORITY_SCHEMA_TYPES = {
        'Organization': {
            'required': ['name', 'url'],
            'recommended': ['logo', 'sameAs', 'contactPoint'],
            'ai_boost': 1.5
        },
        'Article': {
            'required': ['headline', 'author', 'datePublished', 'image'],
            'recommended': ['publisher', 'dateModified', 'articleBody'],
            'ai_boost': 2.0
        },
        'FAQPage': {
            'required': ['mainEntity'],
            'recommended': ['speakable', 'inLanguage'],
            'ai_boost': 3.2
        },
        'Person': {
            'required': ['name'],
            'recommended': ['url', 'sameAs', 'jobTitle', 'worksFor'],
            'ai_boost': 1.8
        },
        'LocalBusiness': {
            'required': ['name', 'address'],
            'recommended': ['telephone', 'openingHours', 'geo'],
            'ai_boost': 2.5
        },
        'VideoObject': {
            'required': ['name', 'thumbnailUrl', 'uploadDate'],
            'recommended': ['duration', 'transcript', 'contentUrl'],
            'ai_boost': 2.2
        }
    }
    
    def calculate_schema_completeness(self, schema: Dict[str, Any], schema_type: str) -> float:
        """Calculate schema completeness score"""
        if schema_type not in self.PRIORITY_SCHEMA_TYPES:
            return 50.0
        
        config = self.PRIORITY_SCHEMA_TYPES[schema_type]
        required = config['required']
        recommended = config['recommended']
        
        score = 0.0
        for field in required:
            if field in schema:
                score += 20.0
        
        for field in recommended:
            if field in schema:
                score += 10.0
        
        return min(100.0, score)
    
    def validate_dom_fidelity(self, schema: Dict, content: str) -> Dict[str, Any]:
        """Validate schema matches visible content"""
        issues = []
        score = 100.0
        
        # Check headline matches
        if 'headline' in schema:
            if schema['headline'].lower() not in content.lower():
                issues.append("Headline not found in content")
                score -= 20.0
        
        # Check author matches
        if 'author' in schema:
            author = schema['author']
            if isinstance(author, dict):
                author_name = author.get('name', '')
            else:
                author_name = str(author)
            if author_name.lower() not in content.lower():
                issues.append("Author not found in content")
                score -= 15.0
        
        return {
            'fidelity_score': score,
            'issues': issues,
            'passes': score >= 80
        }
    
    def get_schema_recommendations(self, content_type: str) -> List[str]:
        """Get schema recommendations for content type"""
        recs = []
        
        if content_type == 'article':
            recs.extend([
                "Add Article schema with headline, author, datePublished",
                "Include FAQPage schema for Q&A sections",
                "Add Person schema for author E-E-A-T",
                "Include VideoObject if video embedded"
            ])
        elif content_type == 'local':
            recs.extend([
                "Add LocalBusiness schema with name, address  telephone",
                "Include geo coordinates for map visibility",
                "Add openingHours for local pack eligibility",
                "Include aggregateRating for review display"
            ])
        elif content_type == 'product':
            recs.extend([
                "Add Product schema with name  image  offers",
                "Include AggregateRating for reviews",
                "Add Brand and Organization schemas",
                "Include sku or category information"
            ])
        
        return recs
