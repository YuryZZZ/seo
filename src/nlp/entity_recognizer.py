"""Entity Recognizer for SEO/GEO Framework.

Extracts structured entities from text using regex patterns.
"""

from dataclasses import dataclass
from typing import List, Dict, Optional
import re

@dataclass
class Entity:
    """Represents a recognized entity.
    
    Attributes:
        text: The matched text
        entity_type: Type of entity (EMAIL, URL, PHONE, etc.)
        start: Start position in original text
        end: End position in original text
    """
    text: str
    entity_type: str
    start: int
    end: int

class EntityRecognizer:
    """Pattern-based entity extractor.
    
    Uses regular expressions to identify common entity types
    in text content.
    """
    
    def __init__(self):
        self.patterns = {
            'EMAIL': r'[\w.-]+@[\w.-]+\.\w{2,}',
            'URL': r'https?://[\w./-]+(?:\?[\w=&-]+)?',
            'PHONE': r'\+?\d[\d\s\-\(\)]{7,}\d',
            'DATE': r'\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}[/-]\d{1,2}[/-]\d{1,2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{1,2},? \d{4})\b',
            'MONEY': r'[\$€£]\d{1,3}(?:,\d{3})*(?:\.\d{2})?',
            'PERCENTAGE': r'\d+(?:\.\d+)?%',
            'HASHTAG': r'#\w+',
            'MENTION': r'@\w+',
            'IP_ADDRESS': r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b',
        }
        
        self.compiled_patterns = {
            name: re.compile(pattern, re.IGNORECASE)
            for name, pattern in self.patterns.items()
        }
    
    def extract(self, text: str) -> List[Entity]:
        """Extract all entities from text.
        
        Args:
            text: Input text to analyze
            
        Returns:
            List of Entity objects sorted by position
        """
        entities = []
        for entity_type, pattern in self.compiled_patterns.items():
            for match in pattern.finditer(text):
                entities.append(Entity(
                    text=match.group(),
                    entity_type=entity_type,
                    start=match.start(),
                    end=match.end()
                ))
        return sorted(entities, key=lambda e: e.start)
    
    def extract_by_type(self, text: str, entity_type: str) -> List[Entity]:
        """Extract entities of a specific type.
        
        Args:
            text: Input text to analyze
            entity_type: Type of entity to extract
            
        Returns:
            List of Entity objects of the specified type
        """
        if entity_type not in self.compiled_patterns:
            return []
        
        pattern = self.compiled_patterns[entity_type]
        return [
            Entity(
                text=match.group(),
                entity_type=entity_type,
                start=match.start(),
                end=match.end()
            )
            for match in pattern.finditer(text)
        ]
    
    def get_unique_entities(self, text: str) -> Dict[str, List[str]]:
        """Get unique entities grouped by type.
        
        Args:
            text: Input text to analyze
            
        Returns:
            Dictionary mapping entity types to unique values
        """
        entities = self.extract(text)
        result: Dict[str, List[str]] = {}
        for entity in entities:
            if entity.entity_type not in result:
                result[entity.entity_type] = []
            if entity.text not in result[entity.entity_type]:
                result[entity.entity_type].append(entity.text)
        return result
    
    def redact_entities(self, text: str, entity_types: Optional[List[str]] = None) -> str:
        """Redact sensitive entities from text.
        
        Args:
            text: Input text
            entity_types: Types to redact (None = all types)
            
        Returns:
            Text with entities replaced by [ENTITY_TYPE]
        """
        entities = self.extract(text)
        result = text
        
        for entity in reversed(entities):
            if entity_types is None or entity.entity_type in entity_types:
                result = result[:entity.start] + f'[{entity.entity_type}]' + result[entity.end:]
        
        return result
