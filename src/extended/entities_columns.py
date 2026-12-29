"""Entities columns for SEO/GEO framework.

This module defines the EntitiesColumns class for entity extraction and
knowledge graph integration in SEO content optimization.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
import json
import re
from collections import Counter
import logging

logger = logging.getLogger(__name__)


@dataclass
class EntitiesColumns:
    """Columns for entity extraction and knowledge graph integration.
    
    Attributes:
        primary_entity_mid: MID (Machine ID) of the primary entity from Google Knowledge Graph
        supporting_entity_mids: List of MIDs for supporting entities
        about_schema_urls: URLs referenced in about/mentions schema markup
        mentions_schema_urls: URLs referenced in mentions schema markup
        entity_density_score: Score representing entity density in content (0-1)
        semantic_salience_map: JSON string mapping entities to their semantic salience scores
    """
    
    primary_entity_mid: Optional[str] = None
    supporting_entity_mids: List[str] = field(default_factory=list)
    about_schema_urls: List[str] = field(default_factory=list)
    mentions_schema_urls: List[str] = field(default_factory=list)
    entity_density_score: float = 0.0
    semantic_salience_map: str = field(default_factory=lambda: json.dumps({}))
    
    def extract_entities(self, text: str, title: Optional[str] = None) -> Dict[str, Any]:
        """Extract entities from text using NLP techniques.
        
        Args:
            text: The text content to analyze
            title: Optional title for context
            
        Returns:
            Dictionary containing extracted entities and their metadata
        """
        try:
            # Initialize result structure
            result = {
                'entities': [],
                'primary_entity': None,
                'supporting_entities': [],
                'entity_density': 0.0,
                'semantic_salience': {}
            }
            
            if not text:
                logger.warning("No text provided for entity extraction")
                return result
            
            # Combine title and text for analysis
            full_text = f"{title} {text}" if title else text
            
            # Basic entity extraction using NLP patterns
            entities = self._extract_named_entities(full_text)
            
            if not entities:
                logger.info("No entities found in text")
                return result
            
            # Calculate entity density
            word_count = len(full_text.split())
            entity_count = len(entities)
            result['entity_density'] = entity_count / max(word_count, 1)
            self.entity_density_score = result['entity_density']
            
            # Identify primary entity (most frequent or in title)
            primary_entity = self._identify_primary_entity(entities, title)
            if primary_entity:
                result['primary_entity'] = primary_entity
                # In a real implementation, this would query Google Knowledge Graph API
                # For now, we'll create a simulated MID
                self.primary_entity_mid = f"/m/{hash(primary_entity['name']) % 1000000:06d}"
            
            # Identify supporting entities
            supporting_entities = [e for e in entities if e != primary_entity] if primary_entity else entities[1:]
            result['supporting_entities'] = supporting_entities[:10]  # Limit to top 10
            
            # Generate simulated MIDs for supporting entities
            self.supporting_entity_mids = [
                f"/m/{hash(entity['name']) % 1000000:06d}"
                for entity in result['supporting_entities'][:5]
            ]
            
            # Calculate semantic salience
            salience_map = self._calculate_semantic_salience(entities, full_text)
            result['semantic_salience'] = salience_map
            self.semantic_salience_map = json.dumps(salience_map)
            
            # Extract schema URLs from text (simulated)
            self.about_schema_urls = self._extract_schema_urls(full_text, 'about')
            self.mentions_schema_urls = self._extract_schema_urls(full_text, 'mentions')
            
            result['entities'] = entities
            logger.info(f"Extracted {len(entities)} entities with density {result['entity_density']:.3f}")
            
            return result
            
        except Exception as e:
            logger.error(f"Error extracting entities: {e}")
            return {
                'entities': [],
                'primary_entity': None,
                'supporting_entities': [],
                'entity_density': 0.0,
                'semantic_salience': {}
            }
    
    def _extract_named_entities(self, text: str) -> List[Dict[str, Any]]:
        """Extract named entities from text using pattern matching.
        
        In a production environment, this would use spaCy, NLTK, or similar NLP library.
        This is a simplified implementation for demonstration.
        """
        entities = []
        
        # Common entity patterns
        patterns = {
            'PERSON': r'\b([A-Z][a-z]+ [A-Z][a-z]+)\b',  # Simple person name pattern
            'ORG': r'\b([A-Z][a-z]+ (?:Inc|Corp|LLC|Ltd|Company))\b',
            'GPE': r'\b([A-Z][a-z]+(?: [A-Z][a-z]+)* (?:City|State|Country))\b',
            'PRODUCT': r'\b([A-Z][a-z]+(?: [A-Z][a-z]+)* (?:Pro|Max|Plus|Edition))\b',
        }
        
        # Also look for capitalized phrases (common entity indicator)
        capitalized_phrases = re.findall(r'\b([A-Z][a-z]+(?: [A-Z][a-z]+)+)\b', text)
        
        for phrase in capitalized_phrases:
            # Skip common non-entities
            if len(phrase.split()) > 4 or phrase in ['The', 'And', 'For', 'With']:
                continue
                
            # Determine entity type based on patterns
            entity_type = 'OTHER'
            for type_name, pattern in patterns.items():
                if re.match(pattern, phrase):
                    entity_type = type_name
                    break
            
            entities.append({
                'name': phrase,
                'type': entity_type,
                'count': text.count(phrase)
            })
        
        # Remove duplicates and sort by frequency
        unique_entities = {}
        for entity in entities:
            name = entity['name']
            if name not in unique_entities:
                unique_entities[name] = entity
            else:
                unique_entities[name]['count'] += entity['count']
        
        sorted_entities = sorted(
            unique_entities.values(),
            key=lambda x: x['count'],
            reverse=True
        )
        
        return sorted_entities[:20]  # Return top 20 entities
    
    def _identify_primary_entity(self, entities: List[Dict[str, Any]], title: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Identify the primary entity from the list of entities."""
        if not entities:
            return None
        
        # If title is provided, look for entities in title
        if title:
            title_entities = [e for e in entities if e['name'].lower() in title.lower()]
            if title_entities:
                return max(title_entities, key=lambda x: x['count'])
        
        # Otherwise, return the most frequent entity
        return entities[0]
    
    def _calculate_semantic_salience(self, entities: List[Dict[str, Any]], text: str) -> Dict[str, float]:
        """Calculate semantic salience scores for entities.
        
        Salience is calculated based on:
        1. Frequency in text
        2. Position (earlier mentions are more salient)
        3. Context (surrounding important words)
        """
        if not entities:
            return {}
        
        salience_map = {}
        total_mentions = sum(entity['count'] for entity in entities)
        
        for entity in entities:
            # Base salience from frequency
            freq_score = entity['count'] / max(total_mentions, 1)
            
            # Position bonus (entities mentioned early get higher salience)
            first_position = text.find(entity['name'])
            position_score = 1.0 - (first_position / max(len(text), 1))
            
            # Context bonus (check for proximity to important words)
            important_words = ['important', 'key', 'main', 'primary', 'essential', 'critical']
            context_score = 0.0
            for word in important_words:
                if word in text.lower():
                    # Check if entity is near important word
                    entity_positions = [m.start() for m in re.finditer(re.escape(entity['name']), text)]
                    word_positions = [m.start() for m in re.finditer(word, text.lower())]
                    
                    for ep in entity_positions:
                        for wp in word_positions:
                            distance = abs(ep - wp)
                            if distance < 100:  # Within 100 characters
                                context_score += 0.1
            
            # Combine scores (weighted)
            total_score = (freq_score * 0.5) + (position_score * 0.3) + (min(context_score, 0.2))
            salience_map[entity['name']] = round(total_score, 3)
        
        # Normalize scores to sum to 1.0
        total_salience = sum(salience_map.values())
        if total_salience > 0:
            salience_map = {k: v/total_salience for k, v in salience_map.items()}
        
        return salience_map
    
    def _extract_schema_urls(self, text: str, schema_type: str) -> List[str]:
        """Extract URLs that might be referenced in schema markup.
        
        This is a simplified implementation. In production, this would
        parse actual schema markup or use dedicated schema extraction tools.
        """
        # Look for URL patterns in text
        url_pattern = r'https?://(?:[-\w.]|(?:%[\da-fA-F]{2}))+[/\w .-]*/?'
        urls = re.findall(url_pattern, text)
        
        # Filter and limit results
        filtered_urls = []
        for url in urls:
            # Basic filtering
            if len(url) > 50:  # Skip very long URLs
                continue
            if url.endswith(('.png', '.jpg', '.jpeg', '.gif', '.css', '.js')):
                continue
            
            filtered_urls.append(url)
        
        # Return top 5 URLs for each schema type
        return filtered_urls[:5]
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert the dataclass to a dictionary."""
        return {
            'primary_entity_mid': self.primary_entity_mid,
            'supporting_entity_mids': self.supporting_entity_mids,
            'about_schema_urls': self.about_schema_urls,
            'mentions_schema_urls': self.mentions_schema_urls,
            'entity_density_score': self.entity_density_score,
            'semantic_salience_map': self.semantic_salience_map
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'EntitiesColumns':
        """Create an EntitiesColumns instance from a dictionary."""
        return cls(
            primary_entity_mid=data.get('primary_entity_mid'),
            supporting_entity_mids=data.get('supporting_entity_mids', []),
            about_schema_urls=data.get('about_schema_urls', []),
            mentions_schema_urls=data.get('mentions_schema_urls', []),
            entity_density_score=data.get('entity_density_score', 0.0),
            semantic_salience_map=data.get('semantic_salience_map', json.dumps({}))
        )
