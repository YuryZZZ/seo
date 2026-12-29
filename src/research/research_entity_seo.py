"""
Entity SEO Research Module
Research on entity optimization and Knowledge Graph integration.
"""
from typing import Dict, Any, List
from dataclasses import dataclass

@dataclass
class EntityInsight:
    """Entity research insight"""
    metric: str
    value: float
    source: str

class EntitySEOResearcher:
    """
    Research module for Entity SEO and Knowledge Graph.
    
    Key Statistics (2025):
    - Google Knowledge Graph: 54 billion entities, 1.6 trillion facts
    - Only 12.4% of domains use structured data
    - 72.6% of first-page results use schema markup
    - 36% more likely in AI summaries with comprehensive schema
    - Entity reconciliation requires 3+ matching properties
    """
    
    def __init__(self):
        self.insights = self._load_insights()
    
    def _load_insights(self) -> List[EntityInsight]:
        return [
            EntityInsight('kg_entities', 54e9, 'Google'),
            EntityInsight('kg_facts', 1.6e12, 'Google'),
            EntityInsight('schema_adoption', 12.4, 'HTTP Archive'),
            EntityInsight('first_page_schema', 72.6, 'Schema Study'),
            EntityInsight('ai_summary_boost', 36.0, 'AI Research'),
        ]
    
    def calculate_entity_score(self, content: Dict[str, Any]) -> Dict[str, Any]:
        """Calculate entity optimization score"""
        score = 20.0
        factors = {}
        
        # Entity MID presence
        if content.get('entity_mid'):
            score += 25.0
            factors['has_mid'] = True
        
        # Schema completeness
        schema_score = content.get('schema_completeness_score', 0)
        score += schema_score * 0.20
        factors['schema_score'] = schema_score
        
        # sameAs links (critical for entity disambiguation)
        sameas_count = len(content.get('sameas_links', []))
        if sameas_count >= 5:
            score += 20.0
        elif sameas_count >= 3:
            score += 15.0
        elif sameas_count >= 1:
            score += 10.0
        factors['sameas_count'] = sameas_count
        
        # Wikipedia/Wikidata links
        external_links = str(content.get('external_links_out', []))
        if 'wikipedia.org' in external_links:
            score += 15.0
            factors['has_wikipedia'] = True
        if 'wikidata.org' in external_links:
            score += 10.0
            factors['has_wikidata'] = True
        
        # Named entity recognition
        entity_count = content.get('named_entities_count', 0)
        if entity_count >= 10:
            score += 10.0
        factors['entity_count'] = entity_count
        
        return {
            'entity_score': min(100.0, score),
            'factors': factors
        }
    
    def get_entity_recommendations(self, content: Dict[str, Any]) -> List[str]:
        """Get recommendations for entity optimization"""
        recs = []
        
        if not content.get('entity_mid'):
            recs.append("Add primary entity MID from Knowledge Graph")
        
        if len(content.get('sameas_links', [])) < 3:
            recs.append("Add sameAs links to Wikipedia, Wikidata, and social profiles")
        
        schema_score = content.get('schema_completeness_score', 0)
        if schema_score < 70:
            recs.append("Improve schema completeness with all required properties")
        
        external_links = str(content.get('external_links_out', []))
        if 'wikipedia.org' not in external_links:
            recs.append("Link to relevant Wikipedia articles")
        
        return recs
    
    def calculate_disambiguation_score(self, content: Dict[str, Any]) -> float:
        """Calculate entity disambiguation confidence"""
        score = 0.0
        
        # Need 3+ matching properties for reconciliation
        properties = 0
        
        if content.get('entity_name'):
            properties += 1
        if content.get('entity_mid'):
            properties += 1
        if content.get('sameas_links'):
            properties += 1
        if content.get('entity_description'):
            properties += 1
        if content.get('entity_url'):
            properties += 1
        
        if properties >= 5:
            score = 95.0
        elif properties >= 4:
            score = 80.0
        elif properties >= 3:
            score = 65.0
        elif properties >= 2:
            score = 40.0
        else:
            score = 20.0
        
        return score
