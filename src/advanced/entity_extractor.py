"""
Advanced Entity Extractor for SEO/GEO Framework
Uses spaCy/NLTK for NER, entity linking, and MID lookup
"""
import spacy
import nltk
from typing import Dict, List, Any, Optional, Tuple
import requests
import json
from dataclasses import dataclass
from enum import Enum
import re

@dataclass
class Entity:
    """Represents a detected entity"""
    text: str
    label: str
    start_char: int
    end_char: int
    confidence: float
    mid: Optional[str] = None
    wikipedia_url: Optional[str] = None
    dbpedia_url: Optional[str] = None
    types: List[str] = None
    
    def __post_init__(self):
        if self.types is None:
            self.types = []

class EntityType(Enum):
    """Entity types for classification"""
    PERSON = "PERSON"
    ORGANIZATION = "ORG"
    LOCATION = "LOC"
    PRODUCT = "PRODUCT"
    EVENT = "EVENT"
    DATE = "DATE"
    MONEY = "MONEY"
    PERCENT = "PERCENT"
    WORK_OF_ART = "WORK_OF_ART"
    LAW = "LAW"
    LANGUAGE = "LANGUAGE"

class EntityExtractor:
    """Advanced entity extraction with linking capabilities"""
    
    def __init__(self, model_name: str = "en_core_web_lg"):
        """
        Initialize entity extractor
        
        Args:
            model_name: spaCy model name
        """
        try:
            self.nlp = spacy.load(model_name)
        except OSError:
            print(f"Downloading spaCy model: {model_name}")
            spacy.cli.download(model_name)
            self.nlp = spacy.load(model_name)
        
        # Download NLTK resources if needed
        try:
            nltk.data.find('tokenizers/punkt')
        except LookupError:
            nltk.download('punkt')
        try:
            nltk.data.find('averaged_perceptron_tagger')
        except LookupError:
            nltk.download('averaged_perceptron_tagger')
        
        # Initialize entity linking services
        self.wikidata_api = "https://www.wikidata.org/w/api.php"
        self.dbpedia_api = "http://lookup.dbpedia.org/api/search"
        
    def extract_entities(self, text: str) -> List[Entity]:
        """
        Extract named entities from text
        
        Args:
            text: Input text
            
        Returns:
            List of Entity objects
        """
        doc = self.nlp(text)
        entities = []
        
        for ent in doc.ents:
            entity = Entity(
                text=ent.text,
                label=ent.label_,
                start_char=ent.start_char,
                end_char=ent.end_char,
                confidence=0.9  # spaCy doesn't provide confidence scores
            )
            entities.append(entity)
        
        return entities
    
    def link_to_wikidata(self, entity: Entity) -> Optional[str]:
        """
        Link entity to Wikidata and get MID
        
        Args:
            entity: Entity object
            
        Returns:
            Wikidata MID or None
        """
        params = {
            "action": "wbsearchentities",
            "format": "json",
            "language": "en",
            "search": entity.text,
            "type": "item"
        }
        
        try:
            response = requests.get(self.wikidata_api, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data.get("search"):
                    first_result = data["search"][0]
                    entity.mid = first_result.get("id")
                    entity.wikipedia_url = first_result.get("url")
                    return entity.mid
        except Exception as e:
            print(f"Error linking to Wikidata: {e}")
        
        return None
    
    def link_to_dbpedia(self, entity: Entity) -> Optional[str]:
        """
        Link entity to DBpedia
        
        Args:
            entity: Entity object
            
        Returns:
            DBpedia URI or None
        """
        params = {
            "format": "json",
            "query": entity.text,
            "maxResults": 1
        }
        
        try:
            response = requests.get(self.dbpedia_api, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data.get("docs"):
                    first_doc = data["docs"][0]
                    entity.dbpedia_url = first_doc.get("resource")
                    entity.types = first_doc.get("type", [])
                    return entity.dbpedia_url
        except Exception as e:
            print(f"Error linking to DBpedia: {e}")
        
        return None
    
    def extract_entity_relationships(self, text: str) -> List[Dict[str, Any]]:
        """
        Extract relationships between entities
        
        Args:
            text: Input text
            
        Returns:
            List of relationship dictionaries
        """
        doc = self.nlp(text)
        relationships = []
        
        # Extract dependency relationships
        for token in doc:
            if token.ent_type_ and token.head.ent_type_:
                relationship = {
                    "subject": token.text,
                    "subject_type": token.ent_type_,
                    "relation": token.dep_,
                    "object": token.head.text,
                    "object_type": token.head.ent_type_
                }
                relationships.append(relationship)
        
        return relationships
    
    def generate_entity_graph(self, text: str) -> Dict[str, Any]:
        """
        Generate entity relationship graph
        
        Args:
            text: Input text
            
        Returns:
            Entity graph structure
        """
        entities = self.extract_entities(text)
        relationships = self.extract_entity_relationships(text)
        
        # Link entities to knowledge bases
        for entity in entities:
            self.link_to_wikidata(entity)
            self.link_to_dbpedia(entity)
        
        graph = {
            "entities": [
                {
                    "text": e.text,
                    "type": e.label,
                    "mid": e.mid,
                    "wikipedia": e.wikipedia_url,
                    "dbpedia": e.dbpedia_url,
                    "types": e.types
                }
                for e in entities
            ],
            "relationships": relationships,
            "entity_count": len(entities),
            "entity_types": {e.label for e in entities}
        }
        
        return graph
    
    def calculate_entity_density(self, text: str) -> Dict[str, float]:
        """
        Calculate entity density metrics
        
        Args:
            text: Input text
            
        Returns:
            Density metrics
        """
        entities = self.extract_entities(text)
        words = len(text.split())
        
        if words == 0:
            return {
                "entity_density": 0.0,
                "unique_entity_density": 0.0,
                "entity_per_sentence": 0.0
            }
        
        unique_entities = len({e.text.lower() for e in entities})
        sentences = len(list(self.nlp(text).sents))
        
        return {
            "entity_density": len(entities) / words,
            "unique_entity_density": unique_entities / words,
            "entity_per_sentence": len(entities) / sentences if sentences > 0 else 0
        }

# Example usage
if __name__ == "__main__":
    extractor = EntityExtractor()
    sample_text = "Apple Inc. was founded by Steve Jobs in Cupertino, California in 1976."
    
    entities = extractor.extract_entities(sample_text)
    print(f"Extracted {len(entities)} entities:")
    for entity in entities:
        print(f"  - {entity.text} ({entity.label})")
    
    graph = extractor.generate_entity_graph(sample_text)
    print(f"\nEntity Graph: {json.dumps(graph, indent=2)}")
    
    density = extractor.calculate_entity_density(sample_text)
    print(f"\nEntity Density: {density}")
