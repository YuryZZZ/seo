"""Knowledge Graph integration with Wikidata and DBpedia."""
import os
import re
import logging
from typing import Dict, Any, List, Optional, Set
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import aiohttp
import asyncio
from functools import lru_cache

logger = logging.getLogger(__name__)


@dataclass
class KGEntity:
    """Represents a Knowledge Graph entity."""
    id: str
    label: str
    description: str
    aliases: List[str] = field(default_factory=list)
    claims: Dict[str, Any] = field(default_factory=dict)
    sitelinks: Dict[str, str] = field(default_factory=dict)
    mid: Optional[str] = None  # Google Knowledge Graph MID


class WikidataClient:
    """
    Wikidata API client for entity lookup and enrichment.
    
    Wikidata contains 54B+ entities and 1.6T+ facts.
    Only 12.4% of domains use schema, but 72.6% of first-page results have schema.
    """
    
    API_BASE = "https://www.wikidata.org/w/api.php"
    SPARQL_ENDPOINT = "https://query.wikidata.org/sparql"
    
    def __init__(self, cache_ttl: int = 86400):  # 24-hour default cache
        self.cache_ttl = cache_ttl
        self._cache: Dict[str, Any] = {}
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session
    
    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
    
    def _get_cached(self, key: str) -> Optional[Any]:
        if key in self._cache:
            entry = self._cache[key]
            if datetime.now() - entry["timestamp"] < timedelta(seconds=self.cache_ttl):
                return entry["data"]
            del self._cache[key]
        return None
    
    def _set_cached(self, key: str, data: Any):
        self._cache[key] = {
            "timestamp": datetime.now(),
            "data": data
        }
    
    async def search_entities(
        self,
        search: str,
        language: str = "en",
        limit: int = 10,
        type: str = "item"
    ) -> List[Dict[str, Any]]:
        """
        Search for entities using wbsearchentities API.
        
        Args:
            search: Search term
            language: Language code
            limit: Max results
            type: 'item' or 'property'
        """
        cache_key = f"search:{search}:{language}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached
        
        session = await self._get_session()
        params = {
            "action": "wbsearchentities",
            "search": search,
            "language": language,
            "limit": limit,
            "type": type,
            "format": "json"
        }
        
        async with session.get(self.API_BASE, params=params) as response:
            data = await response.json()
            results = data.get("search", [])
            self._set_cached(cache_key, results)
            return results
    
    async def get_entity(self, entity_id: str) -> Optional[KGEntity]:
        """
        Get entity by ID using wbgetentities API.
        
        Args:
            entity_id: Wikidata entity ID (e.g., Q42 for Douglas Adams)
        """
        cache_key = f"entity:{entity_id}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached
        
        session = await self._get_session()
        params = {
            "action": "wbgetentities",
            "ids": entity_id,
            "format": "json"
        }
        
        async with session.get(self.API_BASE, params=params) as response:
            data = await response.json()
            entities = data.get("entities", {})
            
            if entity_id not in entities:
                return None
            
            entity_data = entities[entity_id]
            entity = self._parse_entity(entity_data)
            self._set_cached(cache_key, entity)
            return entity
    
    def _parse_entity(self, data: Dict) -> KGEntity:
        """Parse Wikidata entity response."""
        labels = data.get("labels", {})
        descriptions = data.get("descriptions", {})
        aliases = data.get("aliases", {})
        claims = data.get("claims", {})
        sitelinks = data.get("sitelinks", {})
        
        # Get English label and description
        label = labels.get("en", {}).get("value", "")
        description = descriptions.get("en", {}).get("value", "")
        alias_list = [a["value"] for a in aliases.get("en", [])]
        
        # Get Google MID if available
        mid = None
        if "P646" in claims:  # Freebase ID property
            mid = claims["P646"][0].get("mainsnak", {}).get("datavalue", {}).get("value")
        
        return KGEntity(
            id=data.get("id", ""),
            label=label,
            description=description,
            aliases=alias_list,
            claims=claims,
            sitelinks={k: v.get("url", "") for k, v in sitelinks.items()},
            mid=mid
        )
    
    async def get_claims(self, entity_id: str, property_id: Optional[str] = None) -> Dict[str, Any]:
        """Get claims/properties for an entity."""
        entity = await self.get_entity(entity_id)
        if not entity:
            return {}
        
        if property_id:
            return entity.claims.get(property_id, [])
        return entity.claims
    
    async def resolve_mid(self, entity_id: str) -> Optional[str]:
        """Convert Wikidata ID to Google Knowledge Graph MID."""
        entity = await self.get_entity(entity_id)
        return entity.mid if entity else None
    
    async def query_sparql(self, query: str) -> List[Dict[str, Any]]:
        """Execute SPARQL query against Wikidata."""
        session = await self._get_session()
        headers = {"Accept": "application/sparql-results+json"}
        
        async with session.post(
            self.SPARQL_ENDPOINT,
            data={"query": query, "format": "json"},
            headers=headers
        ) as response:
            data = await response.json()
            return data.get("results", {}).get("bindings", [])


class DBpediaClient:
    """
    DBpedia SPARQL client for structured fact extraction.
    
    DBpedia extracts structured data from Wikipedia.
    """
    
    SPARQL_ENDPOINT = "https://dbpedia.org/sparql"
    
    def __init__(self, cache_ttl: int = 86400):
        self.cache_ttl = cache_ttl
        self._cache: Dict[str, Any] = {}
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session
    
    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
    
    async def query_sparql(self, query: str) -> List[Dict[str, Any]]:
        """Execute SPARQL query against DBpedia."""
        session = await self._get_session()
        headers = {"Accept": "application/sparql-results+json"}
        params = {
            "query": query,
            "format": "json",
            "timeout": 30000
        }
        
        async with session.get(
            self.SPARQL_ENDPOINT,
            params=params,
            headers=headers
        ) as response:
            data = await response.json()
            return data.get("results", {}).get("bindings", [])
    
    async def get_resource(self, resource_uri: str) -> Dict[str, Any]:
        """Fetch DBpedia resource data."""
        query = f"""
        SELECT ?p ?o WHERE {{
            <{resource_uri}> ?p ?o .
        }} LIMIT 100
        """
        results = await self.query_sparql(query)
        return self._parse_results(results)
    
    async def extract_facts(
        self,
        entity_name: str,
        properties: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Extract structured facts about an entity."""
        if properties is None:
            properties = [
                "rdfs:label", "rdfs:comment", "dbo:abstract",
                "dbo:thumbnail", "foaf:homepage", "dbo:wikiPageExternalLink"
            ]
        
        # Build SPARQL query
        props_pattern = " ".join(f"OPTIONAL {{ ?entity {p} ?{p.split(':')[1]} . }}" 
                                 for p in properties)
        
        query = f"""
        SELECT * WHERE {{
            ?entity rdfs:label ?label .
            FILTER(LANG(?label) = 'en')
            FILTER(CONTAINS(LCASE(STR(?label)), LCASE('{entity_name}')))
            {props_pattern}
        }} LIMIT 10
        """
        
        results = await self.query_sparql(query)
        return self._parse_results(results)
    
    def _parse_results(self, bindings: List[Dict]) -> Dict[str, Any]:
        """Parse SPARQL results into structured data."""
        parsed = {}
        for binding in bindings:
            for key, value in binding.items():
                if key not in parsed:
                    parsed[key] = []
                parsed[key].append(value.get("value", ""))
        return parsed


class KnowledgeGraphIntegrator:
    """
    Integrates multiple knowledge sources for SEO content enrichment.
    """
    
    def __init__(self):
        self.wikidata = WikidataClient()
        self.dbpedia = DBpediaClient()
    
    async def close(self):
        await self.wikidata.close()
        await self.dbpedia.close()
    
    async def enrich_content(
        self,
        content: str,
        entities: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Enrich content with knowledge graph data.
        
        Args:
            content: Text content to enrich
            entities: Optional list of entity names to look up
            
        Returns:
            Dictionary with enrichment data
        """
        # Extract potential entities from content if not provided
        if not entities:
            entities = self._extract_entities(content)
        
        enriched = {
            "entities": [],
            "links": {},
            "schema_suggestions": []
        }
        
        for entity_name in entities[:10]:  # Limit to 10 entities
            # Search Wikidata
            wd_results = await self.wikidata.search_entities(entity_name)
            
            if wd_results:
                entity_id = wd_results[0].get("id")
                entity = await self.wikidata.get_entity(entity_id)
                
                if entity:
                    enriched["entities"].append({
                        "name": entity.label,
                        "wikidata_id": entity_id,
                        "mid": entity.mid,
                        "description": entity.description,
                        "url": f"https://www.wikidata.org/wiki/{entity_id}"
                    })
                    
                    # Add link suggestion
                    if entity.sitelinks.get("enwiki"):
                        enriched["links"][entity.label] = entity.sitelinks["enwiki"]
        
        return enriched
    
    async def find_related_entities(
        self,
        entity_id: str,
        depth: int = 1
    ) -> List[KGEntity]:
        """Find entities related to the given entity."""
        related = []
        
        # Get claims for the entity
        claims = await self.wikidata.get_claims(entity_id)
        
        # Extract related entity IDs from claims
        for prop_id, claim_list in claims.items():
            for claim in claim_list:
                mainsnak = claim.get("mainsnak", {})
                if mainsnak.get("datatype") == "wikibase-item":
                    related_id = mainsnak.get("datavalue", {}).get("value", {}).get("id")
                    if related_id:
                        entity = await self.wikidata.get_entity(related_id)
                        if entity:
                            related.append(entity)
        
        return related[:20]  # Limit to 20 related entities
    
    def generate_entity_schema(
        self,
        entity: KGEntity,
        schema_type: str = "Thing"
    ) -> Dict[str, Any]:
        """Generate JSON-LD schema from knowledge graph data."""
        schema = {
            "@context": "https://schema.org",
            "@type": schema_type,
            "name": entity.label,
            "description": entity.description,
            "sameAs": []
        }
        
        # Add sameAs links
        if entity.id:
            schema["sameAs"].append(f"https://www.wikidata.org/wiki/{entity.id}")
        if entity.mid:
            schema["sameAs"].append(f"https://g.co/kg/{entity.mid}")
        
        for site, url in entity.sitelinks.items():
            schema["sameAs"].append(url)
        
        return schema
    
    async def validate_entity(self, entity_name: str) -> Dict[str, Any]:
        """Check if entity exists in knowledge graphs."""
        results = await self.wikidata.search_entities(entity_name)
        
        return {
            "exists": len(results) > 0,
            "wikidata_id": results[0].get("id") if results else None,
            "confidence": results[0].get("match", {}).get("score", 0) if results else 0
        }
    
    def _extract_entities(self, content: str) -> List[str]:
        """Extract potential entity names from content."""
        # Simple extraction based on capitalized phrases
        entities = []
        
        # Find proper nouns (capitalized words/phrases)
        pattern = r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\b'
        matches = re.findall(pattern, content)
        
        # Filter common words
        common_words = {"The", "This", "That", "These", "Those", "What", "When", 
                        "Where", "Why", "How", "If", "Then", "And", "But", "Or"}
        
        for match in matches:
            if match not in common_words and len(match) > 2:
                entities.append(match)
        
        # Deduplicate and return top entities
        seen = set()
        unique = []
        for e in entities:
            if e not in seen:
                seen.add(e)
                unique.append(e)
        
        return unique[:20]
