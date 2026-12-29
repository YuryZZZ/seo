"""TASK-105: Vector Embeddings, Cross-Lingual Semantic Search & Knowledge Graph Entity Disambiguation Engine.

Provides high-performance named entity recognition (NER), context-aware polysemy disambiguation
against authoritative registries (Wikidata, Schema.org, Wikipedia, Google Knowledge Graph),
dense vector semantic embedding computation with normalized cosine similarity, cross-lingual
hreflang cluster parity auditing, and automated Schema.org JSON-LD @graph synthesis.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from src.api.schemas import (
    CrossLingualEntityParity,
    CrossLingualParityRequest,
    CrossLingualParityResponse,
    DisambiguationCandidate,
    EntityAuditRequest,
    EntityAuditResponse,
    EntityKnowledgeGraphCatalogResponse,
    ExtractedEntity,
    KnowledgeGraphEntityType,
    SemanticSimilarityRequest,
    SemanticSimilarityResponse,
)

logger = logging.getLogger(__name__)


class EntityEmbeddingEngine:
    """Core analytical engine for Knowledge Graph Entity Disambiguation and Semantic Embeddings."""

    DEFAULT_EMBEDDING_DIMENSION: int = 256

    # -----------------------------------------------------------------------
    # Curated Authoritative Knowledge Graph Ontology
    # -----------------------------------------------------------------------
    AUTHORITATIVE_ONTOLOGY: Dict[str, Dict[str, Any]] = {
        # Technology & Corporations
        "google": {
            "canonical_name": "Google",
            "entity_type": KnowledgeGraphEntityType.ORGANIZATION,
            "schema_type": "Corporation",
            "qid": "Q95",
            "wikipedia_url": "https://en.wikipedia.org/wiki/Google",
            "google_kg_id": "/m/045c7b",
            "description": "American multinational technology company focusing on search, cloud, AI, and advertising.",
            "aliases": ["google llc", "google search", "google inc"],
            "keywords": ["search", "android", "alphabet", "chrome", "cloud", "pagerank", "seo", "ai", "gemini", "tech"],
        },
        "alphabet": {
            "canonical_name": "Alphabet Inc.",
            "entity_type": KnowledgeGraphEntityType.ORGANIZATION,
            "schema_type": "Corporation",
            "qid": "Q20800404",
            "wikipedia_url": "https://en.wikipedia.org/wiki/Alphabet_Inc.",
            "google_kg_id": "/m/012rxshc",
            "description": "Multinational conglomerate created through a restructuring of Google.",
            "aliases": ["alphabet inc", "googl", "goog"],
            "keywords": ["parent company", "holding", "google", "sundar pichai", "nasdaq", "conglomerate"],
        },
        "openai": {
            "canonical_name": "OpenAI",
            "entity_type": KnowledgeGraphEntityType.ORGANIZATION,
            "schema_type": "Corporation",
            "qid": "Q105952674",
            "wikipedia_url": "https://en.wikipedia.org/wiki/OpenAI",
            "google_kg_id": "/g/11c3b_g23p",
            "description": "American artificial intelligence research laboratory and technology company.",
            "aliases": ["openai llc", "chatgpt creator", "openai inc"],
            "keywords": ["ai", "chatgpt", "gpt-4", "llm", "sam altman", "artificial intelligence", "generative ai"],
        },
        "microsoft": {
            "canonical_name": "Microsoft",
            "entity_type": KnowledgeGraphEntityType.ORGANIZATION,
            "schema_type": "Corporation",
            "qid": "Q2283",
            "wikipedia_url": "https://en.wikipedia.org/wiki/Microsoft",
            "google_kg_id": "/m/04sv4",
            "description": "American multinational corporation producing computer software, hardware, and services.",
            "aliases": ["microsoft corp", "microsoft corporation", "msft"],
            "keywords": ["windows", "azure", "bing", "office", "satya nadella", "tech", "copilot"],
        },
        "meta": {
            "canonical_name": "Meta Platforms",
            "entity_type": KnowledgeGraphEntityType.ORGANIZATION,
            "schema_type": "Corporation",
            "qid": "Q380",
            "wikipedia_url": "https://en.wikipedia.org/wiki/Meta_Platforms",
            "google_kg_id": "/m/0gwq0j",
            "description": "American technology conglomerate operating social networking and VR platforms.",
            "aliases": ["meta platforms", "facebook", "facebook inc"],
            "keywords": ["facebook", "instagram", "mark zuckerberg", "whatsapp", "metaverse", "llama"],
        },

        # Polysemous Entities (Context Disambiguation)
        "apple": {
            "is_polysemous": True,
            "candidates": [
                {
                    "label": "Apple Inc.",
                    "entity_type": KnowledgeGraphEntityType.ORGANIZATION,
                    "schema_type": "Corporation",
                    "qid": "Q312",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Apple_Inc.",
                    "google_kg_id": "/m/0k8z",
                    "description": "American multinational technology company that manufactures consumer electronics and software.",
                    "aliases": ["apple computer", "apple inc", "aapl"],
                    "context_keywords": ["tech", "iphone", "mac", "ipad", "tim cook", "cupertino", "ios", "macos", "app store", "silicon", "hardware", "smartphone", "nasdaq"],
                },
                {
                    "label": "Apple (fruit)",
                    "entity_type": KnowledgeGraphEntityType.CONCEPT,
                    "schema_type": "Product",
                    "qid": "Q89",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Apple",
                    "google_kg_id": "/m/014j1m",
                    "description": "Edible fruit produced by an apple tree (Malus domestica).",
                    "aliases": ["malus domestica", "red apple", "green apple"],
                    "context_keywords": ["fruit", "orchard", "cider", "pie", "tree", "eat", "edible", "sweet", "malus", "harvest", "nutrition", "seeds", "recipe", "calories"],
                },
            ],
        },
        "python": {
            "is_polysemous": True,
            "candidates": [
                {
                    "label": "Python (programming language)",
                    "entity_type": KnowledgeGraphEntityType.CONCEPT,
                    "schema_type": "ComputerLanguage",
                    "qid": "Q28865",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Python_(programming_language)",
                    "google_kg_id": "/m/05z1_",
                    "description": "High-level, general-purpose interpreted programming language.",
                    "aliases": ["python 3", "python programming", "python language"],
                    "context_keywords": ["code", "programming", "software", "pip", "script", "developer", "django", "fastapi", "library", "compiler", "syntax", "guido van rossum", "data science"],
                },
                {
                    "label": "Pythonidae (snake)",
                    "entity_type": KnowledgeGraphEntityType.CONCEPT,
                    "schema_type": "Thing",
                    "qid": "Q184018",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Pythonidae",
                    "google_kg_id": "/m/06b_j",
                    "description": "Family of nonvenomous constricting snakes found in Africa, Asia, and Australia.",
                    "aliases": ["python snake", "constrictor", "burmese python"],
                    "context_keywords": ["snake", "reptile", "species", "burmese", "venom", "constrictor", "jungle", "predator", "scales", "zoo", "wildlife", "animal"],
                },
            ],
        },
        "mercury": {
            "is_polysemous": True,
            "candidates": [
                {
                    "label": "Mercury (planet)",
                    "entity_type": KnowledgeGraphEntityType.PLACE,
                    "schema_type": "Place",
                    "qid": "Q308",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Mercury_(planet)",
                    "google_kg_id": "/m/04x_k",
                    "description": "Smallest planet in the Solar System and the closest to the Sun.",
                    "aliases": ["planet mercury", "first planet"],
                    "context_keywords": ["planet", "orbit", "solar system", "sun", "astronomy", "crater", "spacecraft", "celestial", "telescope"],
                },
                {
                    "label": "Mercury (element)",
                    "entity_type": KnowledgeGraphEntityType.CONCEPT,
                    "schema_type": "Thing",
                    "qid": "Q925",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Mercury_(element)",
                    "google_kg_id": "/m/04y56",
                    "description": "Chemical element with the symbol Hg and atomic number 80, known as quicksilver.",
                    "aliases": ["quicksilver", "hydrargyrum", "hg element"],
                    "context_keywords": ["element", "quicksilver", "thermometer", "metal", "liquid", "toxic", "chemistry", "hg", "atomic number 80"],
                },
                {
                    "label": "Mercury (mythology)",
                    "entity_type": KnowledgeGraphEntityType.PERSON,
                    "schema_type": "Person",
                    "qid": "Q1150",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Mercury_(mythology)",
                    "google_kg_id": "/m/04y_4",
                    "description": "Major god in Roman religion and mythology, presiding over commerce and message.",
                    "aliases": ["roman god mercury", "god of commerce"],
                    "context_keywords": ["god", "roman", "mythology", "messenger", "hermes", "pantheon", "temple", "ancient"],
                },
            ],
        },
        "amazon": {
            "is_polysemous": True,
            "candidates": [
                {
                    "label": "Amazon (company)",
                    "entity_type": KnowledgeGraphEntityType.ORGANIZATION,
                    "schema_type": "Corporation",
                    "qid": "Q3884",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Amazon_(company)",
                    "google_kg_id": "/m/0mgkg",
                    "description": "American multinational technology company focusing on e-commerce, cloud computing, and AI.",
                    "aliases": ["amazon.com", "amazon inc", "aws"],
                    "context_keywords": ["ecommerce", "jeff bezos", "aws", "prime", "cloud", "retail", "marketplace", "delivery", "kindle", "shopping"],
                },
                {
                    "label": "Amazon rainforest",
                    "entity_type": KnowledgeGraphEntityType.PLACE,
                    "schema_type": "Place",
                    "qid": "Q177567",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Amazon_rainforest",
                    "google_kg_id": "/m/0h51s",
                    "description": "Moist broadleaf tropical rainforest in the Amazon basin of South America.",
                    "aliases": ["amazon jungle", "amazon basin", "amazon river"],
                    "context_keywords": ["rainforest", "river", "brazil", "jungle", "basin", "biodiversity", "indigenous", "south america", "deforestation", "canopy"],
                },
            ],
        },
        "jaguar": {
            "is_polysemous": True,
            "candidates": [
                {
                    "label": "Jaguar Cars",
                    "entity_type": KnowledgeGraphEntityType.ORGANIZATION,
                    "schema_type": "Corporation",
                    "qid": "Q26678",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Jaguar_Cars",
                    "google_kg_id": "/m/03w9_",
                    "description": "British luxury vehicle brand owned by Jaguar Land Rover.",
                    "aliases": ["jaguar vehicle", "jaguar auto"],
                    "context_keywords": ["car", "vehicle", "land rover", "motor", "engine", "sedan", "auto", "luxury car", "f-type", "dealership"],
                },
                {
                    "label": "Jaguar (animal)",
                    "entity_type": KnowledgeGraphEntityType.CONCEPT,
                    "schema_type": "Thing",
                    "qid": "Q35694",
                    "wikipedia_url": "https://en.wikipedia.org/wiki/Jaguar",
                    "google_kg_id": "/m/03_1b",
                    "description": "Large cat species and the only extant member of the genus Panthera native to the Americas.",
                    "aliases": ["panthera onca", "wild jaguar"],
                    "context_keywords": ["cat", "panthera", "feline", "wildlife", "carnivore", "rainforest", "spotted", "fur", "predator", "big cat"],
                },
            ],
        },

        # SEO & Web Standards
        "schema.org": {
            "canonical_name": "Schema.org",
            "entity_type": KnowledgeGraphEntityType.CONCEPT,
            "schema_type": "WebSite",
            "qid": "Q3475330",
            "wikipedia_url": "https://en.wikipedia.org/wiki/Schema.org",
            "google_kg_id": "/m/0h7prn8",
            "description": "Collaborative, community activity promoting schemas for structured data on the Internet.",
            "aliases": ["schema org", "structured data", "json-ld"],
            "keywords": ["json-ld", "microdata", "structured data", "rdfa", "google", "semantic web", "rich snippet"],
        },
        "pagerank": {
            "canonical_name": "PageRank",
            "entity_type": KnowledgeGraphEntityType.CONCEPT,
            "schema_type": "Thing",
            "qid": "Q184316",
            "wikipedia_url": "https://en.wikipedia.org/wiki/PageRank",
            "google_kg_id": "/m/05w54",
            "description": "Algorithm used by Google Search to rank web pages in their search engine results.",
            "aliases": ["page rank", "pr algorithm"],
            "keywords": ["algorithm", "google", "larry page", "link equity", "backlinks", "ranking", "crawl", "damping factor"],
        },
        "core web vitals": {
            "canonical_name": "Core Web Vitals",
            "entity_type": KnowledgeGraphEntityType.CONCEPT,
            "schema_type": "Thing",
            "qid": "Q106880004",
            "wikipedia_url": "https://en.wikipedia.org/wiki/Web_Vitals",
            "google_kg_id": "/g/11s4f50l4h",
            "description": "Google initiative to provide unified quality signals essential to delivering great user experience.",
            "aliases": ["cwv", "web vitals"],
            "keywords": ["lcp", "inp", "cls", "fcp", "ttfb", "page experience", "crux", "lighthouse", "performance"],
        },
        "knowledge graph": {
            "canonical_name": "Knowledge Graph",
            "entity_type": KnowledgeGraphEntityType.CONCEPT,
            "schema_type": "Thing",
            "qid": "Q33002955",
            "wikipedia_url": "https://en.wikipedia.org/wiki/Knowledge_graph",
            "google_kg_id": "/m/011s0226",
            "description": "Knowledge base used by Google and its services to enhance search engine results with semantic-search information.",
            "aliases": ["google knowledge graph", "kg entity", "knowledge base"],
            "keywords": ["entity", "google", "semantic search", "knowledge panel", "wikidata", "ontology", "sameas"],
        },
        "search engine optimization": {
            "canonical_name": "Search engine optimization",
            "entity_type": KnowledgeGraphEntityType.CONCEPT,
            "schema_type": "Thing",
            "qid": "Q180711",
            "wikipedia_url": "https://en.wikipedia.org/wiki/Search_engine_optimization",
            "google_kg_id": "/m/06w5f",
            "description": "Process of improving the quality and quantity of website traffic from search engines.",
            "aliases": ["seo", "organic search", "seo optimization"],
            "keywords": ["ranking", "google", "search", "keywords", "backlinks", "content", "technical seo", "geo"],
        },

        # Geographic Places
        "new york": {
            "canonical_name": "New York City",
            "entity_type": KnowledgeGraphEntityType.PLACE,
            "schema_type": "City",
            "qid": "Q60",
            "wikipedia_url": "https://en.wikipedia.org/wiki/New_York_City",
            "google_kg_id": "/m/02_286",
            "description": "Most populous city in the United States, located at the southern tip of New York State.",
            "aliases": ["new york city", "nyc", "manhattan"],
            "keywords": ["city", "usa", "manhattan", "brooklyn", "wall street", "broadway", "metropolis"],
        },
        "london": {
            "canonical_name": "London",
            "entity_type": KnowledgeGraphEntityType.PLACE,
            "schema_type": "City",
            "qid": "Q84",
            "wikipedia_url": "https://en.wikipedia.org/wiki/London",
            "google_kg_id": "/m/04jpl",
            "description": "Capital and largest city of England and the United Kingdom.",
            "aliases": ["city of london", "greater london"],
            "keywords": ["city", "uk", "england", "thames", "big ben", "westminster", "capital"],
        },
        "tokyo": {
            "canonical_name": "Tokyo",
            "entity_type": KnowledgeGraphEntityType.PLACE,
            "schema_type": "City",
            "qid": "Q1490",
            "wikipedia_url": "https://en.wikipedia.org/wiki/Tokyo",
            "google_kg_id": "/m/07dfk",
            "description": "Capital and most populous prefecture of Japan.",
            "aliases": ["tokyo metropolis", "edo"],
            "keywords": ["japan", "capital", "shinjuku", "shibuya", "asia", "metropolis"],
        },
        "san francisco": {
            "canonical_name": "San Francisco",
            "entity_type": KnowledgeGraphEntityType.PLACE,
            "schema_type": "City",
            "qid": "Q62",
            "wikipedia_url": "https://en.wikipedia.org/wiki/San_Francisco",
            "google_kg_id": "/m/0d6lp",
            "description": "Commercial, financial, and cultural center of Northern California.",
            "aliases": ["sf", "san francisco bay area"],
            "keywords": ["silicon valley", "california", "golden gate", "bay area", "tech"],
        },
    }

    # Multilingual translation dictionary for cross-lingual alignment
    MULTILINGUAL_SYNONYMS: Dict[str, str] = {
        # German
        "suchmaschinenoptimierung": "search engine optimization",
        "kuenstliche intelligenz": "artificial intelligence",
        "künstliche intelligenz": "artificial intelligence",
        "apfel": "apple",
        "stadt": "city",
        # French
        "optimisation pour les moteurs de recherche": "search engine optimization",
        "intelligence artificielle": "artificial intelligence",
        "pomme": "apple",
        "ville": "city",
        # Spanish
        "optimizacion de motores de busqueda": "search engine optimization",
        "optimización de motores de búsqueda": "search engine optimization",
        "inteligencia artificial": "artificial intelligence",
        "manzana": "apple",
        "ciudad": "city",
        # Japanese (Romaji & Kanji)
        "検索エンジン最適化": "search engine optimization",
        "人工知能": "artificial intelligence",
        "りんご": "apple",
        "リンゴ": "apple",
        "東京": "tokyo",
        "ロンドン": "london",
        "ニューヨーク": "new york",
    }

    def __init__(self) -> None:
        self._compiled_regexes: Dict[str, re.Pattern[str]] = {}
        for key in self.AUTHORITATIVE_ONTOLOGY:
            escaped = re.escape(key)
            self._compiled_regexes[key] = re.compile(rf"\b{escaped}\b", re.IGNORECASE)

    # -----------------------------------------------------------------------
    # Entity Extraction & Disambiguation
    # -----------------------------------------------------------------------

    def extract_entities(
        self,
        text: str,
        title: Optional[str] = None,
        headings: Optional[List[str]] = None,
        min_confidence: float = 0.2,
    ) -> List[ExtractedEntity]:
        """Extract and disambiguate entities from document text with context salience."""
        if not text or not text.strip():
            return []

        lower_text = text.lower()
        headings_lower = [h.lower() for h in (headings or [])]
        title_lower = (title or "").lower()

        # Tokenize content for context keyword matching
        words = re.findall(r"\b\w+\b", lower_text)
        word_counter = Counter(words)
        total_words = len(words)

        extracted: List[ExtractedEntity] = []
        seen_spans: Set[Tuple[int, int]] = set()

        for key, entry in self.AUTHORITATIVE_ONTOLOGY.items():
            pattern = self._compiled_regexes.get(key)
            if not pattern:
                pattern = re.compile(rf"\b{re.escape(key)}\b", re.IGNORECASE)

            matches = list(pattern.finditer(text))
            if not matches:
                continue

            frequency = len(matches)
            in_title = key in title_lower if title_lower else False
            in_heading = any(key in h for h in headings_lower)

            # Calculate salience score (0-100)
            salience = self._compute_salience(
                frequency=frequency,
                total_words=total_words,
                in_title=in_title,
                in_heading=in_heading,
                first_pos=matches[0].start(),
            )

            # Disambiguate entity
            is_polysemous = entry.get("is_polysemous", False)
            if is_polysemous:
                primary, alternatives = self._disambiguate_polysemous(
                    entry=entry,
                    context_words=words,
                    surface_term=key,
                )
            else:
                primary = DisambiguationCandidate(
                    label=entry["canonical_name"],
                    qid=entry.get("qid"),
                    schema_type=entry["schema_type"],
                    wikipedia_url=entry.get("wikipedia_url"),
                    google_kg_id=entry.get("google_kg_id"),
                    description=entry.get("description"),
                    confidence=1.0,
                    match_reasons=["Direct authoritative ontology match", "Unique canonical entity"],
                    aliases=entry.get("aliases", []),
                )
                alternatives = []

            if primary and primary.confidence < min_confidence:
                continue

            # Record each occurrence or representative entity instance
            for m in matches:
                span = (m.start(), m.end())
                if span in seen_spans:
                    continue
                seen_spans.add(span)

                entity_type = (
                    entry.get("entity_type")
                    if not is_polysemous
                    else (primary.match_reasons and KnowledgeGraphEntityType.CONCEPT)
                )
                if is_polysemous and primary:
                    # Resolve entity type from primary candidate
                    for cand in entry.get("candidates", []):
                        if cand.get("label") == primary.label:
                            entity_type = cand.get("entity_type", KnowledgeGraphEntityType.CONCEPT)
                            break

                extracted.append(
                    ExtractedEntity(
                        text=m.group(0),
                        normalized_name=primary.label if primary else key.title(),
                        entity_type=entity_type or KnowledgeGraphEntityType.CONCEPT,
                        start_char=m.start(),
                        end_char=m.end(),
                        salience_score=round(salience, 2),
                        frequency=frequency,
                        in_heading=in_heading,
                        in_title=in_title,
                        primary_disambiguation=primary,
                        alternative_candidates=alternatives,
                    )
                )

        # Sort entities by start character offset
        extracted.sort(key=lambda e: e.start_char)
        return extracted

    def _disambiguate_polysemous(
        self,
        entry: Dict[str, Any],
        context_words: List[str],
        surface_term: str,
    ) -> Tuple[Optional[DisambiguationCandidate], List[DisambiguationCandidate]]:
        """Context-based polysemy resolution using semantic token overlap."""
        candidates_raw = entry.get("candidates", [])
        if not candidates_raw:
            return None, []

        scored_candidates: List[Tuple[float, List[str], Dict[str, Any]]] = []
        context_set = set(context_words)

        for cand in candidates_raw:
            keywords = set(cand.get("context_keywords", []))
            overlap = context_set.intersection(keywords)
            score = len(overlap) * 0.25

            reasons: List[str] = []
            if overlap:
                reasons.append(f"Co-occurring topical context keywords: {', '.join(sorted(overlap)[:4])}")
            else:
                reasons.append("Default prior probability fallback")

            # Normalization
            confidence = min(0.95, 0.40 + score) if overlap else 0.45
            scored_candidates.append((confidence, reasons, cand))

        # Sort by confidence descending
        scored_candidates.sort(key=lambda x: x[0], reverse=True)

        # Normalize confidences across candidates to sum to roughly 1.0
        total_conf = sum(c[0] for c in scored_candidates) or 1.0
        candidates: List[DisambiguationCandidate] = []

        for conf, reasons, cand in scored_candidates:
            norm_conf = round(conf / total_conf, 2)
            candidates.append(
                DisambiguationCandidate(
                    label=cand["label"],
                    qid=cand.get("qid"),
                    schema_type=cand["schema_type"],
                    wikipedia_url=cand.get("wikipedia_url"),
                    google_kg_id=cand.get("google_kg_id"),
                    description=cand.get("description"),
                    confidence=norm_conf,
                    match_reasons=reasons,
                    aliases=cand.get("aliases", []),
                )
            )

        primary = candidates[0] if candidates else None
        alternatives = candidates[1:] if len(candidates) > 1 else []
        return primary, alternatives

    def _compute_salience(
        self,
        frequency: int,
        total_words: int,
        in_title: bool,
        in_heading: bool,
        first_pos: int,
    ) -> float:
        """Compute entity salience score between 0.0 and 100.0."""
        score = 0.0

        # Term frequency weighting
        if total_words > 0:
            tf = frequency / max(10, total_words)
            score += min(40.0, tf * 300.0)
        else:
            score += 10.0

        # Title presence boost
        if in_title:
            score += 35.0

        # Heading presence boost
        if in_heading:
            score += 25.0

        # Positional lead boost (mentioned in first 200 characters)
        if first_pos <= 200:
            score += 15.0

        return max(5.0, min(100.0, score))

    # -----------------------------------------------------------------------
    # Schema.org JSON-LD Generation
    # -----------------------------------------------------------------------

    def generate_jsonld_graph(
        self,
        entities: List[ExtractedEntity],
        page_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Generate authoritative Schema.org JSON-LD @graph with sameAs references."""
        graph_nodes: List[Dict[str, Any]] = []
        seen_qids: Set[str] = set()

        for entity in entities:
            primary = entity.primary_disambiguation
            if not primary:
                continue

            key = primary.qid or primary.label
            if key in seen_qids:
                continue
            seen_qids.add(key)

            same_as_urls: List[str] = []
            if primary.wikipedia_url:
                same_as_urls.append(primary.wikipedia_url)
            if primary.qid:
                same_as_urls.append(f"https://www.wikidata.org/wiki/{primary.qid}")
            if primary.google_kg_id:
                same_as_urls.append(f"https://www.google.com/search?kgmid={primary.google_kg_id}")

            node: Dict[str, Any] = {
                "@type": primary.schema_type,
                "@id": f"{page_url or 'https://example.com'}#{key.lower().replace(' ', '-')}",
                "name": primary.label,
                "description": primary.description or f"Recognized entity {primary.label}",
            }
            if same_as_urls:
                node["sameAs"] = same_as_urls

            graph_nodes.append(node)

        return {
            "@context": "https://schema.org",
            "@graph": graph_nodes,
        }

    # -----------------------------------------------------------------------
    # Dense Vector Semantic Embeddings
    # -----------------------------------------------------------------------

    def compute_text_embedding(
        self,
        text: str,
        dimension: int = DEFAULT_EMBEDDING_DIMENSION,
    ) -> List[float]:
        """Compute deterministic, normalized dense vector representation using n-gram hashing."""
        if dimension <= 0:
            dimension = self.DEFAULT_EMBEDDING_DIMENSION

        vec = [0.0] * dimension
        if not text or not text.strip():
            return vec

        cleaned = re.sub(r"[^\w\s]", " ", text.lower())
        tokens = cleaned.split()

        # Word unigrams and character 3-grams for semantic and morphological representation
        features: List[str] = list(tokens)
        for token in tokens:
            if len(token) >= 3:
                for i in range(len(token) - 2):
                    features.append(token[i : i + 3])

        # Feature hashing into dense vector
        for feature in features:
            h = int(hashlib.sha256(feature.encode("utf-8")).hexdigest(), 16)
            idx = h % dimension
            sign = 1.0 if ((h >> 8) & 1) == 1 else -1.0
            vec[idx] += sign

        # L2 Normalization
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 1e-9:
            vec = [x / norm for x in vec]

        return vec

    def calculate_cosine_similarity(
        self,
        vec_a: List[float],
        vec_b: List[float],
    ) -> Tuple[float, float, float]:
        """Calculate cosine similarity [-1.0, 1.0], normalized percentage [0-100%], and drift [0-100%]."""
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0, 0.0, 100.0

        dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(a * a for a in vec_a))
        norm_b = math.sqrt(sum(b * b for b in vec_b))

        if norm_a < 1e-9 or norm_b < 1e-9:
            return 0.0, 0.0, 100.0

        cosine = max(-1.0, min(1.0, dot_product / (norm_a * norm_b)))
        # Normalized similarity percentage mapped from [-1, 1] to [0, 100]
        similarity_percentage = max(0.0, min(100.0, ((cosine + 1.0) / 2.0) * 100.0))
        semantic_drift = max(0.0, min(100.0, 100.0 - similarity_percentage))

        return round(cosine, 4), round(similarity_percentage, 2), round(semantic_drift, 2)

    def analyze_semantic_similarity(
        self,
        request: SemanticSimilarityRequest,
    ) -> SemanticSimilarityResponse:
        """Perform full semantic vector similarity analysis between two texts."""
        dim = request.dimension
        vec_a = self.compute_text_embedding(request.text_a, dimension=dim)
        vec_b = self.compute_text_embedding(request.text_b, dimension=dim)

        cosine, sim_pct, drift = self.calculate_cosine_similarity(vec_a, vec_b)

        # Vocabulary token comparison
        tokens_a = set(re.findall(r"\b[a-zA-Z]{3,}\b", request.text_a.lower()))
        tokens_b = set(re.findall(r"\b[a-zA-Z]{3,}\b", request.text_b.lower()))

        shared = sorted(list(tokens_a.intersection(tokens_b)))[:15]
        divergent_a = sorted(list(tokens_a - tokens_b))[:15]
        divergent_b = sorted(list(tokens_b - tokens_a))[:15]

        if sim_pct >= 85.0:
            interpretation = "Very high semantic alignment. Concepts and topical entities match closely."
        elif sim_pct >= 70.0:
            interpretation = "Moderate semantic alignment. Core themes align with some stylistic or contextual divergence."
        elif sim_pct >= 50.0:
            interpretation = "Partial topical overlap. Significant divergence in supporting concepts."
        else:
            interpretation = "High semantic drift. The two texts discuss distinct topics or entities."

        return SemanticSimilarityResponse(
            cosine_similarity=cosine,
            similarity_percentage=sim_pct,
            semantic_drift_score=drift,
            shared_topical_tokens=shared,
            divergent_tokens_a=divergent_a,
            divergent_tokens_b=divergent_b,
            interpretation=interpretation,
        )

    # -----------------------------------------------------------------------
    # Cross-Lingual Parity Auditing
    # -----------------------------------------------------------------------

    def audit_cross_lingual_parity(
        self,
        request: CrossLingualParityRequest,
    ) -> CrossLingualParityResponse:
        """Audit entity preservation and semantic equivalence across localized pages."""
        if not request.source_text.strip():
            raise ValueError("Source text cannot be empty.")
        if not request.target_text.strip():
            raise ValueError("Target text cannot be empty.")

        source_entities = self.extract_entities(request.source_text)
        target_entities = self.extract_entities(request.target_text)

        # Also inspect multilingual synonyms
        target_lower = request.target_text.lower()
        additional_target_mentions: Set[str] = set()
        for foreign_word, english_equiv in self.MULTILINGUAL_SYNONYMS.items():
            if foreign_word in target_lower:
                additional_target_mentions.add(english_equiv)

        source_entity_map: Dict[str, ExtractedEntity] = {}
        for e in source_entities:
            key = (e.primary_disambiguation.qid or e.normalized_name) if e.primary_disambiguation else e.normalized_name
            source_entity_map[key] = e

        target_entity_map: Dict[str, ExtractedEntity] = {}
        for e in target_entities:
            key = (e.primary_disambiguation.qid or e.normalized_name) if e.primary_disambiguation else e.normalized_name
            target_entity_map[key] = e

        parity_details: List[CrossLingualEntityParity] = []
        preserved_count = 0
        dropped_entities: List[str] = []
        added_entities: List[str] = []

        all_keys = set(source_entity_map.keys()).union(set(target_entity_map.keys()))

        for key in sorted(all_keys):
            in_source = key in source_entity_map
            in_target = key in target_entity_map

            # Check if covered by multilingual synonym translation
            src_entity = source_entity_map.get(key)
            if not in_target and src_entity:
                norm_lower = src_entity.normalized_name.lower()
                if norm_lower in additional_target_mentions:
                    in_target = True

            qid = None
            if in_source and src_entity and src_entity.primary_disambiguation:
                qid = src_entity.primary_disambiguation.qid
            elif in_target and target_entity_map.get(key) and target_entity_map[key].primary_disambiguation:
                qid = target_entity_map[key].primary_disambiguation.qid

            label = (
                src_entity.normalized_name
                if src_entity
                else target_entity_map[key].normalized_name
            )

            if in_source and in_target:
                status = "PRESERVED"
                preserved_count += 1
                sim = 100.0
            elif in_source and not in_target:
                status = "DROPPED"
                dropped_entities.append(label)
                sim = 0.0
            else:
                status = "ADDED"
                added_entities.append(label)
                sim = 80.0

            parity_details.append(
                CrossLingualEntityParity(
                    entity_label=label,
                    source_present=in_source,
                    target_present=in_target,
                    status=status,
                    wikidata_qid=qid,
                    similarity_score=sim,
                )
            )

        # Semantic vector similarity
        vec_a = self.compute_text_embedding(request.source_text)
        vec_b = self.compute_text_embedding(request.target_text)
        _, vector_sim_pct, _ = self.calculate_cosine_similarity(vec_a, vec_b)

        # Parity score calculation
        total_src = len(source_entity_map)
        if total_src > 0:
            entity_preservation_pct = (preserved_count / total_src) * 100.0
        else:
            entity_preservation_pct = 100.0 if not dropped_entities else 50.0

        # Weighted composite parity score
        semantic_parity_score = round(0.70 * entity_preservation_pct + 0.30 * vector_sim_pct, 2)

        # Status assignment
        if semantic_parity_score >= 85.0 and len(dropped_entities) == 0:
            parity_status = "OPTIMAL"
        elif semantic_parity_score >= 70.0:
            parity_status = "ACCEPTABLE"
        elif semantic_parity_score >= 50.0:
            parity_status = "DEGRADED"
        else:
            parity_status = "CRITICAL"

        # Actionable recommendations
        recs: List[str] = []
        if dropped_entities:
            recs.append(
                f"Missing critical entities in target language: {', '.join(dropped_entities[:5])}. "
                "Localize these entities to maintain equal Information Gain."
            )
        if vector_sim_pct < 60.0:
            recs.append(
                "High semantic divergence detected between source and target versions. "
                "Ensure translated content conveys equivalent topical depth and intent."
            )
        if request.hreflang_expected and parity_status in ("DEGRADED", "CRITICAL"):
            recs.append(
                "Hreflang parity alert: Substantial information loss may trigger Google search "
                "quality disfavoring due to thin or non-equivalent localized pages."
            )
        if not recs:
            recs.append("Excellent cross-lingual entity parity. All major entities are preserved across language clusters.")

        return CrossLingualParityResponse(
            source_lang=request.source_lang,
            target_lang=request.target_lang,
            source_entity_count=total_src,
            target_entity_count=len(target_entity_map),
            preserved_entity_count=preserved_count,
            dropped_entities=dropped_entities,
            added_entities=added_entities,
            semantic_parity_score=semantic_parity_score,
            cross_lingual_vector_similarity=vector_sim_pct,
            hreflang_parity_status=parity_status,
            entity_parity_details=parity_details,
            recommendations=recs,
        )

    # -----------------------------------------------------------------------
    # Document Audit Pipeline
    # -----------------------------------------------------------------------

    def audit_document_entities(
        self,
        request: EntityAuditRequest,
    ) -> EntityAuditResponse:
        """Run full extraction, disambiguation, and JSON-LD markup generation."""
        if not request.text or not request.text.strip():
            raise ValueError("Audit text content cannot be empty.")

        entities = self.extract_entities(
            text=request.text,
            title=request.title,
            headings=request.headings,
            min_confidence=request.min_confidence,
        )

        words = re.findall(r"\b\w+\b", request.text)
        word_count = len(words)
        density = (len(entities) / max(1, word_count)) * 100.0

        # Unique entities and salience ranking
        unique_names = list(dict.fromkeys(e.normalized_name for e in entities))
        top_salient = sorted(entities, key=lambda e: e.salience_score, reverse=True)
        top_salient_names = list(dict.fromkeys(e.normalized_name for e in top_salient))[:10]

        # Generate Schema.org JSON-LD
        jsonld = None
        if request.generate_jsonld and entities:
            jsonld = self.generate_jsonld_graph(entities, page_url=request.page_url)

        # Readiness score (0-100)
        readiness = 0.0
        if len(unique_names) >= 3:
            readiness += 40.0
        elif len(unique_names) >= 1:
            readiness += 20.0

        if any(e.in_title for e in entities):
            readiness += 25.0
        if any(e.in_heading for e in entities):
            readiness += 20.0
        if jsonld and jsonld.get("@graph"):
            readiness += 15.0

        readiness_score = min(100.0, readiness)

        # Actionable recommendations
        recs: List[str] = []
        if not any(e.in_title for e in entities):
            recs.append("Incorporate primary topical entity into page <title> tag to anchor Knowledge Graph salience.")
        if not any(e.in_heading for e in entities):
            recs.append("Include prominent named entities in H1 and H2 subheadings for topic modeling clarity.")
        if density < 0.5:
            recs.append("Entity density is low (< 0.5 per 100 words). Expand topical coverage with related named entities.")
        if not recs:
            recs.append("Knowledge Graph entity presence is robust and well-structured.")

        return EntityAuditResponse(
            total_entities_found=len(entities),
            unique_entities_count=len(unique_names),
            top_salient_entities=top_salient_names,
            entities=entities,
            entity_density_per_100w=round(density, 2),
            jsonld_schema_graph=jsonld,
            knowledge_graph_readiness_score=readiness_score,
            recommendations=recs,
        )

    # -----------------------------------------------------------------------
    # Standards & Catalog
    # -----------------------------------------------------------------------

    def get_catalog(self) -> EntityKnowledgeGraphCatalogResponse:
        """Return authoritative Knowledge Graph ontology catalog and standards."""
        return EntityKnowledgeGraphCatalogResponse(
            supported_types=[t.value for t in KnowledgeGraphEntityType],
            entity_count=len(self.AUTHORITATIVE_ONTOLOGY),
            authoritative_registries=[
                "Wikidata (wikidata.org)",
                "Schema.org (schema.org)",
                "Google Knowledge Graph Search API (kgsearch.googleapis.com)",
                "Wikipedia (wikipedia.org)",
            ],
            standards={
                "min_entity_density_per_100w": 0.5,
                "salience_title_weight": 0.35,
                "salience_heading_weight": 0.25,
                "optimal_semantic_parity_threshold": 85.0,
                "default_embedding_dimension": self.DEFAULT_EMBEDDING_DIMENSION,
            },
        )
